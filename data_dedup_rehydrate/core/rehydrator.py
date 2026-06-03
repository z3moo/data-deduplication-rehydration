from pathlib import Path

from .chunks import extract_chunks
from .chunkstore import build_chunk_store
from .ntfs_raw import ATTR_REPARSE, RawNtfs
from .reparse import parse_dedup_reparse
from .scanner import FileEntry
from .smap import find_smap_entries


def safe_output_name(path):
    name = Path(path).name or "restored.bin"
    bad = '<>:"/\\|?*'
    return "".join("_" if c in bad else c for c in name)


def rehydrate_entry(entry, store):
    stream_name, smap_offset, entries = find_smap_entries(store.stream_blobs(), entry.stream_key, entry.size)
    if not entries:
        raise RuntimeError("smap not found")
    data = extract_chunks(store.data_blobs(), entries)
    if len(data) != entry.size:
        raise RuntimeError("size mismatch")
    return data


def restore_entry(entry, store, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    data = rehydrate_entry(entry, store)
    out_path = out_dir / safe_output_name(entry.path)
    if out_path.exists():
        stem = out_path.stem
        suffix = out_path.suffix
        i = 1
        while True:
            candidate = out_dir / f"{stem}_{i}{suffix}"
            if not candidate.exists():
                out_path = candidate
                break
            i += 1
    out_path.write_bytes(data)
    return out_path


def find_entry(raw_image, target):
    target_low = target.lower().replace("/", "\\")
    ntfs = RawNtfs(raw_image)
    try:
        for rec in ntfs.records():
            path = ntfs.path_of(rec.recno)
            low = path.lower()
            if low != target_low and not low.endswith("\\" + target_low) and Path(path).name.lower() != target_low:
                continue
            attr = rec.first_attr(ATTR_REPARSE)
            if not attr:
                continue
            parsed = parse_dedup_reparse(ntfs.read_attr(attr))
            if parsed:
                return FileEntry(rec.recno, path, Path(path).name, parsed.total_size, parsed.stream_key)
        return None
    finally:
        ntfs.close()


def restore_from_raw(raw_image, target, out_dir=".", dedup_folder=None):
    ntfs = RawNtfs(raw_image)
    try:
        found = None
        target_low = target.lower().replace("/", "\\")
        for rec in ntfs.records():
            path = ntfs.path_of(rec.recno)
            low = path.lower()
            if low != target_low and not low.endswith("\\" + target_low) and Path(path).name.lower() != target_low:
                continue
            attr = rec.first_attr(ATTR_REPARSE)
            if not attr:
                continue
            parsed = parse_dedup_reparse(ntfs.read_attr(attr))
            if parsed:
                found = FileEntry(rec.recno, path, Path(path).name, parsed.total_size, parsed.stream_key)
                break
        if not found:
            raise RuntimeError("file not found")
        store = build_chunk_store(ntfs, dedup_folder)
        return restore_entry(found, store, out_dir)
    finally:
        ntfs.close()
