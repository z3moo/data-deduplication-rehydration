from dataclasses import dataclass
from pathlib import Path

from .chunkstore import build_chunk_store
from .ntfs_raw import ATTR_REPARSE, RawNtfs
from .reparse import parse_dedup_reparse
from .smap import find_smap_entries


@dataclass(frozen=True)
class FileEntry:
    recno: int
    path: str
    name: str
    size: int
    stream_key: bytes
    status: str = "dedup reparse"

    @property
    def stream_key_hex(self):
        return self.stream_key.hex()


def scan_raw(raw_image, dedup_folder=None, verify=False, progress=None):
    ntfs = RawNtfs(raw_image)
    try:
        store = build_chunk_store(ntfs, dedup_folder)
        stream_blobs = None
        entries = []
        for rec in ntfs.records():
            attr = rec.first_attr(ATTR_REPARSE)
            if not attr:
                continue
            parsed = parse_dedup_reparse(ntfs.read_attr(attr))
            if not parsed:
                continue
            path = ntfs.path_of(rec.recno)
            status = "dedup reparse"
            if verify:
                if stream_blobs is None:
                    stream_blobs = store.stream_blobs()
                _, _, smap_entries = find_smap_entries(stream_blobs, parsed.stream_key, parsed.total_size)
                status = "ready" if smap_entries else "smap not found"
            entry = FileEntry(rec.recno, path, Path(path).name, parsed.total_size, parsed.stream_key, status)
            entries.append(entry)
            if progress:
                progress(entry)
        entries.sort(key=lambda e: e.path.lower())
        return entries
    finally:
        ntfs.close()
