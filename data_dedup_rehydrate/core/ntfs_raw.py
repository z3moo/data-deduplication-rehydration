import struct
from dataclasses import dataclass
from pathlib import Path

ATTR_DATA = 0x80
ATTR_FILENAME = 0x30
ATTR_REPARSE = 0xC0


def u16(b, o): return struct.unpack_from("<H", b, o)[0]
def u32(b, o): return struct.unpack_from("<I", b, o)[0]
def u64(b, o): return struct.unpack_from("<Q", b, o)[0]


@dataclass
class Attribute:
    type: int
    nonresident: bool
    name: str
    size: int
    data: bytes = b""
    runs: tuple = ()


@dataclass
class Record:
    recno: int
    name: str
    parent: int
    names: list
    attrs: list

    def first_attr(self, typ, name=""):
        return next((a for a in self.attrs if a.type == typ and a.name == name), None)


def apply_fixup(record, sector_size):
    record = bytearray(record)
    usa_off = u16(record, 4)
    usa_cnt = u16(record, 6)
    if not usa_off or not usa_cnt:
        return bytes(record)
    usa = record[usa_off:usa_off + usa_cnt * 2]
    sig = usa[:2]
    for i in range(1, usa_cnt):
        end = i * sector_size - 2
        if end + 2 <= len(record) and record[end:end + 2] == sig:
            record[end:end + 2] = usa[i * 2:i * 2 + 2]
    return bytes(record)


def decode_runs(data):
    out = []
    i = 0
    lcn = 0
    while i < len(data) and data[i]:
        header = data[i]
        i += 1
        len_size = header & 0x0F
        off_size = header >> 4
        run_len = int.from_bytes(data[i:i + len_size], "little")
        i += len_size
        if off_size:
            raw = data[i:i + off_size]
            rel = int.from_bytes(raw, "little", signed=bool(raw[-1] & 0x80))
            i += off_size
            lcn += rel
            out.append((lcn, run_len))
        else:
            out.append((None, run_len))
    return tuple(out)


def parse_attrs(record):
    out = []
    off = u16(record, 0x14)
    while off + 16 <= len(record):
        typ = u32(record, off)
        if typ == 0xFFFFFFFF:
            break
        length = u32(record, off + 4)
        if length <= 0 or off + length > len(record):
            break
        nonresident = bool(record[off + 8])
        name_len = record[off + 9]
        name_off = u16(record, off + 10)
        name = ""
        if name_len:
            name = record[off + name_off:off + name_off + name_len * 2].decode("utf-16le", "ignore")
        if nonresident:
            run_off = u16(record, off + 32)
            out.append(Attribute(typ, True, name, u64(record, off + 48), runs=decode_runs(record[off + run_off:off + length])))
        else:
            value_len = u32(record, off + 16)
            value_off = u16(record, off + 20)
            out.append(Attribute(typ, False, name, value_len, data=record[off + value_off:off + value_off + value_len]))
        off += length
    return out


def parse_record(raw, recno, sector_size):
    if raw[:4] != b"FILE":
        return None
    record = apply_fixup(raw, sector_size)
    attrs = parse_attrs(record)
    names = []
    for attr in attrs:
        if attr.type != ATTR_FILENAME or len(attr.data) < 66:
            continue
        parent = u64(attr.data, 0) & 0xFFFFFFFFFFFF
        name_len = attr.data[64]
        namespace = attr.data[65]
        name = attr.data[66:66 + name_len * 2].decode("utf-16le", "ignore")
        names.append((name, parent, namespace))
    if not names:
        return None
    best = next((item for item in names if item[2] != 2), names[0])
    return Record(recno, best[0], best[1], names, attrs)


class RawNtfs:
    def __init__(self, raw_path):
        self.raw_path = Path(raw_path)
        self.fh = open(self.raw_path, "rb")
        boot = self.fh.read(512)
        self.bytes_per_sector = u16(boot, 0x0B)
        self.sectors_per_cluster = boot[0x0D]
        self.cluster_size = self.bytes_per_sector * self.sectors_per_cluster
        self.mft_lcn = u64(boot, 0x30)
        fr = struct.unpack_from("b", boot, 0x40)[0]
        self.record_size = self.cluster_size * fr if fr > 0 else 1 << (-fr)
        self._records = None

    def close(self):
        try:
            self.fh.close()
        except Exception:
            pass

    def read_attr(self, attr):
        if not attr.nonresident:
            return attr.data[:attr.size]
        out = bytearray()
        left = attr.size
        for lcn, run_len in attr.runs:
            if left <= 0:
                break
            take = min(left, run_len * self.cluster_size)
            if lcn is None:
                out += b"\x00" * take
            else:
                self.fh.seek(lcn * self.cluster_size)
                out += self.fh.read(take)
            left -= take
        return bytes(out)

    def load_records(self):
        if self._records is not None:
            return self._records
        self.fh.seek(self.mft_lcn * self.cluster_size)
        mft0 = apply_fixup(self.fh.read(self.record_size), self.bytes_per_sector)
        data_attr = next(a for a in parse_attrs(mft0) if a.type == ATTR_DATA and a.name == "")
        mft_bytes = self.read_attr(data_attr)
        records = {}
        for recno in range(len(mft_bytes) // self.record_size):
            rec = parse_record(mft_bytes[recno * self.record_size:(recno + 1) * self.record_size], recno, self.bytes_per_sector)
            if rec:
                records[recno] = rec
        self._records = records
        return records

    def records(self):
        return self.load_records().values()

    def path_of(self, recno, memo=None):
        if memo is None:
            memo = {}
        if recno in memo:
            return memo[recno]
        records = self.load_records()
        rec = records.get(recno)
        if not rec:
            return ""
        if recno == 5 or rec.parent == recno:
            memo[recno] = rec.name
        else:
            parent = self.path_of(rec.parent, memo)
            memo[recno] = (parent + "\\" if parent else "") + rec.name
        return memo[recno]
