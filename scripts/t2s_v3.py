"""Build the experimental t2s R3 recovery from pinned, unmodified file inputs."""
import argparse
import gzip
import hashlib
from pathlib import Path
import stat
import struct
import subprocess

from t2s_repack import pad, validator
from t2s_versions import LIMIT, header

BOOT = "948d0f6570f91595c7daddd4b79b843f6843845d8a2fad06769bcebd0af71527"
VENDOR = "742b84c6dc9ded84b3377234ff1a6b518c261f036b2d2172509fea18f6fa3185"
TWRP = "53e1a14a1e58c3bbf5ab2884ff26b11d6de844b51e02bcaead27c7dcd0c2545e"
KERNEL = "60cf6f80ac967f045c57df12ecc426b30e79beffcea6f327a601adcdad69526e"
DTB = "72ead6f0b54282fc3cc5787e33d92c85bc1c095f07099f6f177e2f47c5b37d76"
TRAILER = validator["SAMSUNG_MARKER"]
parse = validator["ramdisk_entries"]
require = validator["require"]
align = validator["align"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pinned(path, digest):
    require(path.is_file() and 4096 < path.stat().st_size <= LIMIT, "Expected a regular image")
    data = path.read_bytes()
    require(sha(data) == digest, f"Unexpected input: {path.name}")
    return data


def vendor_parts(data):
    require(data[:8] == b"VNDRBOOT" and struct.unpack_from("<I", data, 8)[0] == 3,
            "Expected a v3 vendor boot header")
    page, _, _, size = struct.unpack_from("<4I", data, 12)
    hs, dtb = struct.unpack_from("<II", data, 2096)
    require(page == 2048 and hs == 2112 and size > 0, "Unexpected vendor geometry")
    start = align(hs, page)
    tree = start + align(size, page)
    require(tree + dtb <= len(data) and sha(data[tree:tree + dtb]) == DTB, "Wrong vendor DTB")
    return data[start:start + size]


def entry(name, mode, body, inode, uid=0, gid=0):
    label = name.encode() + b"\0"
    fields = (inode, mode, uid, gid, 1, 0, len(body), 0, 0, 0, 0, len(label), 0)
    prefix = b"070701" + b"".join(f"{value:08x}".encode() for value in fields)
    return pad(prefix + label, 4) + pad(bytes(body), 4)


def owners(raw):
    pos = 0
    result = {}
    while True:
        fields = [int(raw[k:k + 8], 16) for k in range(pos + 6, pos + 110, 8)]
        end = pos + 110 + fields[11]
        name = raw[pos + 110:end - 1].decode()
        if name == "TRAILER!!!":
            return result
        require(fields[4] == 1 and fields[9:11] == [0, 0], f"Unexpected special file: {name}")
        result[name] = fields[2:4]
        pos = align(align(end, 4) + fields[6], 4)


def check_modules(vendor):
    load = bytes(vendor["lib/modules/modules.load"][1])
    names = load.decode().splitlines()
    require(len(names) == len(set(names)) == 274, "Incomplete module order")
    for name in names:
        key = "lib/modules/" + name
        require(key in vendor and name.endswith(".ko") and "/" not in name,
                f"Missing vendor module: {name}")
    require({"ufs-exynos-core.ko", "tzdev.ko", "s3c2410_wdt.ko", "mcd-panel.ko"} <= set(names),
            "Required storage, TEE, watchdog or display module absent")
    return load


def overlay(rec, vendor):
    # The loader supplies vendor first. Never mix the old stock modules into this kernel.
    result = {name: value for name, value in rec.items() if not name.startswith("lib/modules/")}
    result["lib/modules/modules.load.recovery"] = (0o100644, check_modules(vendor))
    # An existing, non-empty /etc from vendor cannot become the old /system/etc symlink.
    # Mirror the recovery files, particularly recovery.fstab, over the vendor directory.
    for name, value in rec.items():
        if name == "system/etc" or name.startswith("system/etc/"):
            result[name[7:]] = value
    require(result["etc/recovery.fstab"] == rec["system/etc/recovery.fstab"], "Wrong fstab")
    merged = dict(vendor)
    merged.update(result)
    for path in result.keys() & vendor.keys():
        require(stat.S_IFMT(result[path][0]) == stat.S_IFMT(vendor[path][0]),
                f"Conflicting file types for {path}")
    names = "ramdisk-files.txt"
    sums = "ramdisk-files.sha256sum"
    result[names] = (rec[names][0], "".join(f"{n}\n" for n in sorted(merged)).encode())
    merged[names] = result[names]
    listing = "".join(f"{sha(b)}  ./{n}\n" for n, (m, b) in sorted(merged.items())
                      if n != sums and stat.S_ISREG(m))
    result[sums] = (rec[sums][0], listing.encode())
    return result


def archive(entries, ids):
    parts = []
    for i, (name, (mode, body)) in enumerate(sorted(entries.items()), 1):
        require(not name.startswith("/") and ".." not in name.split("/"), "Invalid path")
        source = "system/" + name if name == "etc" or name.startswith("etc/") else name
        parts.append(entry(name, mode, body, 400000 + i, *ids[source]))
    parts.append(entry("TRAILER!!!", 0, b"", 0))
    raw = pad(b"".join(parts), 512)
    return subprocess.run(["gzip", "-n", "-9", "-c"], input=raw, stdout=subprocess.PIPE,
                          check=True).stdout


def assemble(boot, ramdisk):
    # Retain the actual matching kernel and version/patch word, replacing only its ramdisk.
    header(boot, len(boot), 3)
    k = struct.unpack_from("<I", boot, 8)[0]
    start = 4096 + align(k, 4096)
    require(sha(boot[4096:4096 + k]) == KERNEL and not any(boot[44:4096]),
            "Unexpected kernel or command line")
    prefix = bytearray(boot[:start])
    struct.pack_into("<I", prefix, 12, len(ramdisk))
    result = bytes(prefix) + pad(ramdisk, 4096) + TRAILER
    require(len(result) <= LIMIT, "Image exceeds recovery capacity")
    return result


def verify(image, boot, expected):
    current, _ = header(image, len(image), 3)
    base, _ = header(boot, len(boot), 3)
    k, r = struct.unpack_from("<II", image, 8)
    start = 4096 + align(k, 4096)
    require(current == base and image[:12] == boot[:12] and image[16:start] == boot[16:start],
            "Kernel or version drift")
    require(image[start+r:] == bytes(-r % 4096) + TRAILER, "Bad padding or trailer")
    actual = parse(image[start:start+r])
    require(actual.keys() == expected.keys(), "Unexpected file list")
    for name in actual:
        require(actual[name] == expected[name], f"Recovery mismatch for {name}")
    require(actual["init"] == (0o120750, b"/system/bin/init") and "system/bin/recovery" in actual,
            "Missing recovery entry point")
    print(f"Verified v3 header version value {current}, {len(actual)} entries, {len(image)} bytes")
    print("SHA-256", sha(image))


def build(source, public, output):
    boot = pinned(public / "boot.img", BOOT)
    vendor = parse(vendor_parts(pinned(public / "vendor_boot.img", VENDOR)))
    require(source.is_file() and source.stat().st_size <= LIMIT, "Expected v2 input file")
    data = source.read_bytes()
    _, length = header(data, len(data), 2)
    start = 4096 + align(struct.unpack_from("<I", data, 8)[0], 4096)
    compressed = data[start:start + length]
    rec = parse(compressed)
    raw = gzip.decompress(compressed)
    require(sha(raw) == TWRP, "Unexpected recovery ramdisk")
    entries = overlay(rec, vendor)
    rd = archive(entries, owners(raw))
    image = assemble(boot, rd)
    verify(image, boot, entries)
    with output.open("xb") as stream:
        stream.write(image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.source, args.public, args.output)
