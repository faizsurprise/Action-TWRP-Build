"""Read-only SM-G996B recovery header and Keymaster correlation. No partition writes."""
import argparse
from pathlib import Path
import re
import struct


# Reference from the public Floppy OneUI 1.1.2 release used for this comparison.
# This is an input to a diagnostic only. Never write this value into an image.
REFERENCE = 160000
LIMIT = 64 * 1024 * 1024


def version(word):
    return (word >> 25) * 10000 + ((word >> 18) & 127) * 100 + ((word >> 11) & 127)


def header(data, length, layout):
    if len(data) < 4096 or data[:8] != b"ANDROID!" or not 4096 < length <= LIMIT:
        raise ValueError("Invalid t2s image size or magic")
    if struct.unpack_from("<I", data, 40)[0] != layout:
        raise ValueError(f"Expected header v{layout}")
    kernel, other, field, size = struct.unpack_from("<4I", data, 8)
    start = 4096 + ((kernel + 4095) & ~4095)
    if layout == 3:
        if size != 1580 or not kernel or not other or start + other > length:
            raise ValueError("Invalid v3 boot sections")
        return version(field), None
    if layout != 2 or struct.unpack_from("<I", data, 36)[0] != 4096:
        raise ValueError("Expected t2s recovery v2 with 4096-byte pages")
    n, offset, size, dtb = struct.unpack_from("<IQII", data, 1632)
    if (not all((kernel, field, n, dtb)) or size != 1660
            or offset != start + ((field + 4095) & ~4095)
            or offset + ((n + 4095) & ~4095) + dtb > length):
        raise ValueError("Invalid recovery section lengths")
    return version(struct.unpack_from("<I", data, 44)[0]), field


def read_image(path, layout):
    with path.open("rb") as stream:
        return header(stream.read(4096), path.stat().st_size, layout)


def failure(log):
    pairs = set(re.findall(rb"key_os_version\((\d+)\)\s*>\s*_os_version\((\d+)\)", log))
    if len(pairs) != 1:
        raise ValueError("Need a single unambiguous Keymaster OS version rejection")
    required, received = map(int, pairs.pop())
    if required <= received:
        raise ValueError("Inconsistent Keymaster version comparison")
    return required, received


def report(recovery, reference, rejection=None):
    declared, length = recovery
    inferred = version(length)
    lines = ["### SM-G996B storage compatibility check", "",
             f"* Reference boot version in Keymaster units is {reference}.",
             f"* Recovery v2 declares {declared} at byte 44.",
             f"* Byte 16 holds the ramdisk length of {length:,} bytes. "
             f"Interpreting it as a v3 version gives {inferred}."]
    if rejection is not None:
        required, received = rejection
        lines.append(f"* Keymaster rejected a key requiring {required} and received {received}.")
        if required == reference and received == inferred and received != declared:
            lines.append("* The logged values match the boot reference and the alternate field "
                         "interpretation. This supports a layout mismatch without proving its source.")
        else:
            lines.append("* These observations do not uniquely support the layout hypothesis.")
    if rejection is not None or (declared < reference and inferred < reference):
        lines.extend(["", "**Decryption blocked or at risk. Do not flash this as a storage fix.**"])
    else:
        lines.extend(["", "**Inconclusive. A header check cannot establish decryption support.**"])
    lines.extend(["", "The two layouts assign different meanings to byte 16. "
                  "Keep the v2 size field intact. Never format data to resolve a version mismatch."])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recovery", type=Path)
    parser.add_argument("--boot", type=Path, help="Local v3 Android boot image")
    parser.add_argument("--log", type=Path, help="Local recovery kernel log with a version rejection")
    args = parser.parse_args()
    try:
        reference = read_image(args.boot, 3)[0] if args.boot else REFERENCE
        rejection = failure(args.log.read_bytes()) if args.log else None
        with args.recovery.open("rb") as image:
            v3 = image.read(44)[40:44] == struct.pack("<I", 3)
        if v3:
            value = read_image(args.recovery, 3)[0]
            if value != reference:
                raise ValueError("R3 header differs from the Android boot version")
            print("### SM-G996B JHZA6 R3 experimental recovery")
            print(f"V3 header matches Android at {value}. Runtime Keymaster and decryption untested.")
            print("Requires the matching Floppy OneUI 1.1.2 KN vendor_boot and DTBO.")
            if rejection:
                print(f"Supplied log reports a rejection. Required {rejection[0]}, received {rejection[1]}.")
        else:
            print(report(read_image(args.recovery, 2), reference, rejection))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
