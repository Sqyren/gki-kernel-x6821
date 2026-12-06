#!/usr/bin/env python3
"""Repack a GKI Image into an Infinix X6821 64 MiB Boot v4 image with AVB0 + AVBf."""
import argparse
import gzip
import hashlib
import struct
import sys


def align4k(n: int) -> int:
    return (n + 4095) & ~4095


def main() -> None:
    ap = argparse.ArgumentParser(description="Pack X6821 Boot v4 image with AVB0/AVBf")
    ap.add_argument("--stock-boot", required=True, help="Path to stock boot_b.bin (64 MiB)")
    ap.add_argument("--image", required=True, help="Path to compiled uncompressed Image")
    ap.add_argument("--out", required=True, help="Output boot image path")
    args = ap.parse_args()

    stock = open(args.stock_boot, "rb").read()
    total_size = len(stock)

    magic, old_ksize, rsize, _osver, hsize = struct.unpack("<8sIIII", stock[:24])
    hver = struct.unpack("<I", stock[40:44])[0]
    if magic != b"ANDROID!" or hver != 4:
        sys.exit(f"Error: Expected ANDROID! v4 header, got {magic!r} v{hver}")

    old_k_off = align4k(hsize)
    old_r_off = old_k_off + align4k(old_ksize)
    stock_ramdisk = stock[old_r_off : old_r_off + rsize]

    f_magic, _maj, _min, old_orig_size, old_vb_off, old_vb_size = struct.unpack(
        ">4sIIQQQ", stock[-64:-28]
    )
    if f_magic != b"AVBf":
        sys.exit("Error: Stock boot image missing AVBf footer")

    vb_block = bytearray(stock[old_vb_off : old_vb_off + old_vb_size])
    if vb_block[:4] != b"AVB0":
        sys.exit("Error: Missing AVB0 descriptor block")

    auth_size, _aux_size = struct.unpack(">QQ", vb_block[12:28])
    desc_off = 256 + auth_size
    tag, _ = struct.unpack(">QQ", vb_block[desc_off : desc_off + 16])
    if tag != 2:
        sys.exit(f"Error: Expected AvbHashDescriptor (tag 2), got {tag}")

    part_name_len, salt_len, digest_len, _ = struct.unpack(
        ">IIII", vb_block[desc_off + 56 : desc_off + 72]
    )
    salt_off = desc_off + 132 + part_name_len
    digest_off = salt_off + salt_len
    salt = bytes(vb_block[salt_off : salt_off + salt_len])

    if hashlib.sha256(salt + stock[:old_orig_size]).digest() != bytes(
        vb_block[digest_off : digest_off + digest_len]
    ):
        sys.exit("Error: Stock AVB0 SHA-256 verification failed")

    new_kernel_gz = gzip.compress(open(args.image, "rb").read(), compresslevel=9)
    new_ksize = len(new_kernel_gz)

    hdr = bytearray(stock[: align4k(hsize)])
    struct.pack_into("<I", hdr, 8, new_ksize)

    payload = bytearray()
    payload += hdr
    payload += new_kernel_gz + b"\x00" * (align4k(new_ksize) - new_ksize)
    payload += stock_ramdisk + b"\x00" * (align4k(rsize) - rsize)
    new_image_size = len(payload)

    struct.pack_into(">Q", vb_block, desc_off + 16, new_image_size)
    vb_block[digest_off : digest_off + digest_len] = hashlib.sha256(
        salt + payload
    ).digest()

    out = bytearray(payload)
    new_vb_off = len(out)
    out += vb_block
    if len(out) > total_size - 64:
        sys.exit(f"Error: Packed image ({len(out)} bytes) exceeds partition size")
    out += b"\x00" * (total_size - 64 - len(out))

    footer = bytearray(stock[-64:])
    struct.pack_into(">QQQ", footer, 12, new_image_size, new_vb_off, len(vb_block))
    out += footer

    with open(args.out, "wb") as f:
        f.write(out)

    print(
        f"Wrote {args.out} ({len(out)} bytes) | "
        f"kernel_gz={new_ksize} | vb_off={hex(new_vb_off)}"
    )


if __name__ == "__main__":
    main()
