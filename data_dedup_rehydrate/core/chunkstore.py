from pathlib import Path

from .ntfs_raw import ATTR_DATA, RawNtfs


def _norm_path(path):
    return str(path).replace("/", "\\")


class FolderChunkStore:
    def __init__(self, root):
        self.root = Path(root)
        self._stream_blobs = None
        self._data_blobs = None

    def _files(self, kind):
        roots = []
        if self.root.name.lower().endswith(".ddp"):
            roots.append(self.root / kind)
        elif self.root.name.lower() == "chunkstore":
            roots.extend(p / kind for p in self.root.glob("*.ddp"))
        else:
            roots.extend(p / kind for p in self.root.glob("ChunkStore/*.ddp"))
            roots.extend(p / kind for p in self.root.glob("*.ddp"))
            roots.append(self.root / kind)
        seen = set()
        for base in roots:
            if not base.is_dir():
                continue
            for path in base.rglob("*.ccc"):
                key = path.resolve()
                if key not in seen:
                    seen.add(key)
                    yield path

    def stream_blobs(self):
        if self._stream_blobs is None:
            self._stream_blobs = [(str(p), p.read_bytes()) for p in self._files("Stream")]
        return self._stream_blobs

    def data_blobs(self):
        if self._data_blobs is None:
            self._data_blobs = [(str(p), p.read_bytes()) for p in self._files("Data")]
        return self._data_blobs


class ImageChunkStore:
    def __init__(self, ntfs):
        self.ntfs = ntfs
        self._stream_blobs = None
        self._data_blobs = None

    def _blobs(self, kind):
        out = []
        needle = "\\dedup\\chunkstore\\"
        part = f"\\{kind.lower()}\\"
        for rec in self.ntfs.records():
            path = _norm_path(self.ntfs.path_of(rec.recno))
            low = path.lower()
            if needle not in low or part not in low or not low.endswith(".ccc"):
                continue
            attr = rec.first_attr(ATTR_DATA, "")
            if not attr:
                continue
            out.append((path, self.ntfs.read_attr(attr)))
        return out

    def stream_blobs(self):
        if self._stream_blobs is None:
            self._stream_blobs = self._blobs("Stream")
        return self._stream_blobs

    def data_blobs(self):
        if self._data_blobs is None:
            self._data_blobs = self._blobs("Data")
        return self._data_blobs


class CombinedChunkStore:
    def __init__(self, stores):
        self.stores = [s for s in stores if s]

    def stream_blobs(self):
        out = []
        for store in self.stores:
            out.extend(store.stream_blobs())
        return out

    def data_blobs(self):
        out = []
        for store in self.stores:
            out.extend(store.data_blobs())
        return out


def build_chunk_store(ntfs=None, dedup_folder=None):
    stores = []
    if dedup_folder:
        stores.append(FolderChunkStore(dedup_folder))
    if ntfs:
        stores.append(ImageChunkStore(ntfs))
    return CombinedChunkStore(stores)
