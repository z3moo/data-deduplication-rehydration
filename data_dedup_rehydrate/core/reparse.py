import struct
from dataclasses import dataclass

IO_REPARSE_TAG_DEDUP = 0x80000013


def u16(b, o): return struct.unpack_from("<H", b, o)[0]
def u32(b, o): return struct.unpack_from("<I", b, o)[0]


@dataclass(frozen=True)
class DedupReparse:
    stream_key: bytes
    total_size: int
    payload: bytes

    @property
    def stream_key_hex(self):
        return self.stream_key.hex()


def parse_dedup_reparse(buf):
    if len(buf) < 16 or u32(buf, 0) != IO_REPARSE_TAG_DEDUP:
        return None
    data_len = u16(buf, 4)
    payload = buf[8:8 + data_len] if data_len and 8 + data_len <= len(buf) else buf[8:]

    if len(payload) >= 8:
        count = u16(payload, 4)
        for i in range(count):
            off = 8 + i * 8
            if off + 8 > len(payload):
                break
            typ = u32(payload, off)
            val_len = u16(payload, off + 4)
            val_off = u16(payload, off + 6)
            if typ == 8 and val_len >= 0x34 and val_off + val_len <= len(payload):
                value = payload[val_off:val_off + val_len]
                key = value[0x20:0x30]
                size = u32(value, 0x30)
                if key.strip(b"\x00") and size:
                    return DedupReparse(key, size, payload)

    if len(payload) >= 0xC8:
        key = payload[0xB4:0xC4]
        size = u32(payload, 0xC4)
        if key.strip(b"\x00") and size:
            return DedupReparse(key, size, payload)
    return None
