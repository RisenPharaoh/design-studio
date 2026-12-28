"""Draws Design Studio's icon (app/studio.ico) with the standard library only.

A dark rounded tile with a white sheet on it, crop marks at the sheet's corners and the
registration mark (a ring and a cross) in magenta: the look's own mark. Run once; the .ico
and the 256 px picture (app/studio.png) are kept.
"""
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "studio.ico"
SS = 4  # supersampling for smooth edges


def rounded(x, y, x0, y0, x1, y1, r):
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def in_triangle(x, y, a, b, c):
    def s(p, q, r):
        return (p[0] - r[0]) * (q[1] - r[1]) - (q[0] - r[0]) * (p[1] - r[1])
    d1, d2, d3 = s((x, y), a, b), s((x, y), b, c), s((x, y), c, a)
    neg = d1 < 0 or d2 < 0 or d3 < 0
    pos = d1 > 0 or d2 > 0 or d3 > 0
    return not (neg and pos)


def pixel(u, v):
    """Colour at (u, v) in a 0..1 square, as RGBA."""
    if not rounded(u, v, 0.02, 0.02, 0.98, 0.98, 0.2):
        return (0, 0, 0, 0)
    col = (17, 22, 28, 255)                                   # the tile: the look's ink
    # crop marks round a sheet: a short line beside each corner, outside it
    sx0, sy0, sx1, sy1 = 0.24, 0.20, 0.76, 0.80
    for cx, cy, dx, dy in ((sx0, sy0, -1, -1), (sx1, sy0, 1, -1), (sx0, sy1, -1, 1), (sx1, sy1, 1, 1)):
        along_x = 0.045 <= (u - cx) * dx <= 0.125 and abs(v - cy) <= 0.011       # beside the corner
        along_y = 0.045 <= (v - cy) * dy <= 0.125 and abs(u - cx) <= 0.011       # above or below it
        if along_x or along_y:
            col = (143, 154, 168, 255)
    if sx0 <= u <= sx1 and sy0 <= v <= sy1:                    # the sheet
        col = (255, 255, 255, 255)
        # the registration mark in magenta: a ring and a cross
        r = ((u - 0.5) ** 2 + (v - 0.5) ** 2) ** 0.5
        ring = abs(r - 0.15) <= 0.024
        cross = (abs(u - 0.5) <= 0.017 and abs(v - 0.5) <= 0.255) or (abs(v - 0.5) <= 0.017 and abs(u - 0.5) <= 0.215)
        if ring or cross:
            col = (184, 17, 91, 255)
    return col


def png(size):
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(SS):
                for sx in range(SS):
                    p = pixel((x + (sx + 0.5) / SS) / size, (y + (sy + 0.5) / SS) / size)
                    a = p[3]
                    acc[0] += p[0] * a
                    acc[1] += p[1] * a
                    acc[2] += p[2] * a
                    acc[3] += a
            n = SS * SS
            alpha = acc[3] / n
            if acc[3]:
                row += bytes([round(acc[0] / acc[3]), round(acc[1] / acc[3]), round(acc[2] / acc[3]), round(alpha)])
            else:
                row += b"\x00\x00\x00\x00"
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


def main():
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [png(s) for s in sizes]
    head = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = b""
    for s, data in zip(sizes, images):
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    OUT.write_bytes(head + entries + b"".join(images))
    (OUT.with_suffix(".png")).write_bytes(images[-1])
    print("wrote", OUT)


if __name__ == "__main__":
    main()
