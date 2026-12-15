"""Draws Design Studio's icon (app/studio.ico) with the standard library only.

A dark rounded tile with a white page on it, a blue selection frame around part of the
page and a small pointer: "select what you want to change". Run once; the .ico is kept.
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
    col = (31, 31, 30, 255)                                   # tile
    if rounded(u, v, 0.24, 0.16, 0.70, 0.84, 0.03):            # page
        col = (250, 249, 246, 255)
        if 0.31 <= u <= 0.63 and (0.27 <= v <= 0.31):           # headline line
            col = (128, 130, 132, 255)
        if 0.31 <= u <= 0.58 and any(a <= v <= a + 0.025 for a in (0.38, 0.44, 0.50)):
            col = (190, 190, 186, 255)
        if 0.31 <= u <= 0.63 and 0.58 <= v <= 0.72:              # picture block
            col = (229, 179, 104, 255)
    # blue selection frame around the picture block
    fx0, fy0, fx1, fy1, w = 0.27, 0.54, 0.67, 0.76, 0.035
    if fx0 <= u <= fx1 and fy0 <= v <= fy1 and not (fx0 + w <= u <= fx1 - w and fy0 + w <= v <= fy1 - w):
        col = (47, 111, 214, 255)
    # pointer
    a, b, c = (0.60, 0.62), (0.60, 0.92), (0.82, 0.80)
    if in_triangle(u, v, a, b, c):
        inner = in_triangle(u, v, (0.625, 0.68), (0.625, 0.86), (0.76, 0.79))
        col = (255, 255, 255, 255) if inner else (31, 31, 30, 255)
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
