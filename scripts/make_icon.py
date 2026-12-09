r"""Draws the application icon (build\icon.ico) at 4096 px and shrinks it for every size, so edges are smooth at all of
them and nothing touches the border (no white line on the right). Needs Pillow (developer machine only).
Usage: python scripts\make_icon.py [output.ico]"""
import io
import sys
from pathlib import Path

from PIL import Image, ImageDraw

NAVY, GOLD, WHITE = (20, 40, 75, 255), (201, 168, 76, 255), (255, 255, 255, 255)
SIZES = (16, 24, 32, 48, 64, 128, 256)


def master(n: int = 4096) -> Image.Image:
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = n / 100
    d.rounded_rectangle((1 * u, 1 * u, 99 * u, 99 * u), radius=20 * u, fill=NAVY)
    d.rounded_rectangle((6 * u, 6 * u, 94 * u, 94 * u), radius=14 * u, outline=GOLD, width=round(2.6 * u))
    w = round(4.2 * u)
    d.rounded_rectangle((42 * u, 22 * u, 58 * u, 38 * u), radius=2.5 * u, fill=GOLD)       # the head of the tree
    d.rectangle((50 * u - w / 2, 38 * u, 50 * u + w / 2, 52 * u), fill=WHITE)              # trunk
    d.rectangle((24 * u - w / 2, 52 * u, 76 * u + w / 2, 52 * u + w), fill=WHITE)          # bar
    for cx in (24, 50, 76):
        d.rectangle((cx * u - w / 2, 52 * u, cx * u + w / 2, 62 * u), fill=WHITE)          # drops
        d.rounded_rectangle(((cx - 8) * u, 62 * u, (cx + 8) * u, 78 * u), radius=3 * u, fill=WHITE)
    return img


def write_ico(img: Image.Image, path: Path) -> None:
    frames = []
    for s in SIZES:
        buf = io.BytesIO()
        img.resize((s, s), Image.LANCZOS).save(buf, "PNG")
        frames.append((s, buf.getvalue()))
    head = b"\x00\x00\x01\x00" + len(frames).to_bytes(2, "little")
    offset, entries, data = 6 + 16 * len(frames), b"", b""
    for s, png in frames:
        entries += bytes([s % 256, s % 256, 0, 0]) + (1).to_bytes(2, "little") + (32).to_bytes(2, "little") \
                   + len(png).to_bytes(4, "little") + offset.to_bytes(4, "little")
        data += png
        offset += len(png)
    path.write_bytes(head + entries + data)


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "frontend" / "build" / "icon.ico"
    write_ico(master(), out)
    print("wrote", out)
