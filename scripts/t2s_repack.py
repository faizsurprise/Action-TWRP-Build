"""Repack only the verified 46460098744 recovery. Never write to an input image or device."""
import argparse
import gzip
import hashlib
from pathlib import Path
import runpy
import struct

import t2s_startup
import t2s_policy

baseline = "8edbaa87354bb33c92b6f03bd0a381114149049d2f97094d6f196d198cb00869"
validator = runpy.run_path(str(Path(__file__).with_name("validate-t2s-recovery.py")))


def pad(data, alignment):
    return data + bytes(-len(data) % alignment)


def edit_cpio(archive, edits):
    # Input has already passed the strict gzip/newc parser. Preserve every
    # header field except the size of the modified regular files.
    out = bytearray()
    offset = 0
    changed = set()
    while True:
        header = archive[offset:offset+110]
        size = int(header[54:62], 16)
        length = int(header[94:102], 16)
        name = archive[offset+110:offset+109+length].decode().removeprefix("./")
        start = (offset + 110 + length + 3) & ~3
        end = (start + size + 3) & ~3
        if name == "TRAILER!!!":
            if changed != set(edits):
                raise ValueError("Missing startup files")
            return pad(bytes(out) + archive[offset:end], 512)
        if name in edits:
            payload = edits[name]
            out.extend(header[:54] + f"{len(payload):08x}".encode() + archive[offset+62:start])
            out.extend(pad(payload, 4))
            changed.add(name)
        else:
            out.extend(archive[offset:end])
        offset = end


def image_id(parts):
    digest = hashlib.sha1()
    for part in parts:
        digest.update(part)
        digest.update(struct.pack("<I", len(part)))
    return digest.digest()


def repack(data):
    if hashlib.sha256(data).hexdigest() != baseline:
        raise ValueError("Expected the unpadded recovery.img from run 46460098744")
    k, r = struct.unpack_from("<I4xI", data, 8)
    n, offset, _, b = struct.unpack_from("<IQII", data, 1632)
    start = (4096 + k + 4095) & ~4095
    kernel = data[4096:4096+k]
    dtbo = data[offset:offset+n]
    dtb_start = (offset+n+4095) & ~4095
    dtb = data[dtb_start:dtb_start+b]
    original = data[start:start+r]
    if image_id((kernel, original, b"", dtbo, dtb)) != data[576:596]:
        raise ValueError("Invalid input boot ID")
    entries = validator["ramdisk_entries"](original)
    edits = t2s_startup.transform({f: bytes(entries[f][1]).decode()
                                  for f in (t2s_startup.WD, t2s_startup.UE, t2s_startup.TZ)})
    edits = {name: text.encode() for name, text in edits.items()}
    edits["sepolicy"] = t2s_policy.restore(bytes(entries["sepolicy"][1]))
    compressed = gzip.compress(edit_cpio(gzip.decompress(original), edits), compresslevel=9, mtime=0)
    check = validator["ramdisk_entries"](compressed)
    if check.keys() != entries.keys():
        raise ValueError("Ramdisk membership changed")
    for name, (mode, body) in entries.items():
        expected = edits[name] if name in edits else body
        if check[name] != (mode, expected):
            raise ValueError(f"Unexpected ramdisk change in {name}")
    header = bytearray(data[:start])
    block = pad(compressed, 4096)
    struct.pack_into("<I", header, 16, len(compressed))
    struct.pack_into("<Q", header, 1636, start + len(block))
    header[576:596] = image_id((kernel, compressed, b"", dtbo, dtb))
    result = bytes(header) + block + data[offset:]
    if len(result) > validator["MAX_IMAGE_SIZE"] or not result.endswith(validator["SAMSUNG_MARKER"]):
        raise ValueError("Invalid output length or trailer")
    print(f"Verified {len(entries)} ramdisk entries. Only {', '.join(edits)} changed.")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not args.original.is_file() or args.original.stat().st_size != 63148048:
        parser.error("Expected original 63,148,048-byte image file")
    result = repack(args.original.read_bytes())
    with args.output.open("xb") as stream:
        stream.write(result)
    print(hashlib.sha256(result).hexdigest(), args.output)
