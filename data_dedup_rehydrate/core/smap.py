import struct
from dataclasses import dataclass

SMAP_MAGIC = b"Smap\x01\x04\x04\x01"
SMAP_STRIDE = 0x40


def u64(b, o): return struct.unpack_from("<Q", b, o)[0]


@dataclass(frozen=True)
class SmapEntry:
    chunk_hash: bytes
    length: int

    @property
    def chunk_hash_hex(self):
        return self.chunk_hash.hex()


def parse_smap_entries(blob, smap_offset, total_size):
    for start in range(smap_offset + 0x10, smap_offset + 0x50):
        entries = []
        prev = 0
        pos = start
        while prev < total_size and pos - 8 >= 0 and pos + 16 <= len(blob):
            cumulative = u64(blob, pos - 8)
            if cumulative <= prev or cumulative > total_size:
                break
            chunk_hash = blob[pos:pos + 16]
            if not chunk_hash.strip(b"\x00"):
                break
            entries.append(SmapEntry(chunk_hash, cumulative - prev))
            prev = cumulative
            pos += SMAP_STRIDE
        if prev == total_size:
            return entries
    return None


def find_smap_entries(stream_blobs, stream_key, total_size):
    for name, blob in stream_blobs:
        pos = blob.find(stream_key)
        while pos != -1:
            magic = blob.find(SMAP_MAGIC, pos, min(len(blob), pos + 0x400))
            if magic != -1:
                entries = parse_smap_entries(blob, magic, total_size)
                if entries:
                    return name, magic, entries
            pos = blob.find(stream_key, pos + 1)
    return None, None, None
