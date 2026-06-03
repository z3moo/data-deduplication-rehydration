import ctypes
import struct

CHUNK_PAYLOAD_OFF = 0x30
CHUNK_MAGIC_OFF = 0x28
XPRESS_FORMAT = 3


def u32(b, o): return struct.unpack_from("<I", b, o)[0]


def xpress_decompress(data, out_size):
    try:
        ntdll = ctypes.WinDLL("ntdll")
    except AttributeError as exc:
        raise RuntimeError("XPRESS unavailable") from exc

    ws1 = ctypes.c_ulong()
    ws2 = ctypes.c_ulong()
    status = ntdll.RtlGetCompressionWorkSpaceSize(XPRESS_FORMAT, ctypes.byref(ws1), ctypes.byref(ws2))
    if status:
        raise RuntimeError("XPRESS unavailable")

    src = ctypes.create_string_buffer(data)
    dst = ctypes.create_string_buffer(out_size)
    workspace = ctypes.create_string_buffer(ws1.value)
    final_size = ctypes.c_ulong()
    status = ntdll.RtlDecompressBufferEx(
        XPRESS_FORMAT,
        dst,
        out_size,
        src,
        len(data),
        ctypes.byref(final_size),
        workspace,
    )
    if status or final_size.value != out_size:
        raise RuntimeError("XPRESS decompress failed")
    return dst.raw[:out_size]


def extract_chunk_from_blobs(data_blobs, chunk_hash, out_size):
    for name, blob in data_blobs:
        pos = blob.find(chunk_hash)
        while pos != -1:
            ckhr = pos - CHUNK_MAGIC_OFF
            if ckhr >= 0 and blob[ckhr:ckhr + 4] == b"Ckhr" and ckhr + 0x10 <= len(blob):
                stored_size = u32(blob, ckhr + 0x0C)
                start = pos + CHUNK_PAYLOAD_OFF
                end = start + stored_size
                if end <= len(blob):
                    payload = blob[start:end]
                    if stored_size == out_size:
                        return payload
                    return xpress_decompress(payload, out_size)
            pos = blob.find(chunk_hash, pos + 1)
    raise RuntimeError("chunk extraction failed")


def extract_chunks(data_blobs, entries):
    out = bytearray()
    for entry in entries:
        out += extract_chunk_from_blobs(data_blobs, entry.chunk_hash, entry.length)
    return bytes(out)
