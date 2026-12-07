"""Sprite strips: loading, scaling, trimming.

Each animation is one PNG strip in the Sprites folder (16 cells left to right), listed in
Sprites/anims.txt. On Windows the strips are decoded and resampled by GDI+, which is part
of Windows itself, so the app needs nothing beyond Python's standard library.
"""
import os
from array import array


class Frame:
    __slots__ = ("cell_w", "cell_h", "baseline", "off_x", "off_y", "w", "h", "px", "_mirror")

    def __init__(self, cell_w, cell_h, baseline, off_x, off_y, w, h, px):
        self.cell_w, self.cell_h, self.baseline = cell_w, cell_h, baseline
        self.off_x, self.off_y, self.w, self.h = off_x, off_y, w, h
        self.px = px            # premultiplied BGRA bytes, w*h*4, art faces right
        self._mirror = None

    def mirrored(self):
        """Pixels flipped left-right (built on first use)."""
        if self._mirror is None:
            src = array("I", self.px)
            out = array("I")
            w = self.w
            for y in range(self.h):
                row = src[y * w:(y + 1) * w]
                row.reverse()
                out.extend(row)
            self._mirror = out.tobytes()
        return self._mirror


class Anim:
    __slots__ = ("name", "frames")

    def __init__(self, name, frames):
        self.name, self.frames = name, frames

    @property
    def count(self):
        return len(self.frames)


def trim(cell_w, cell_h, baseline, bgra):
    """Crop a premultiplied BGRA cell to the bounding box of its visible pixels."""
    alpha = bytes(bgra[3::4])
    x0, x1, y0, y1 = cell_w, -1, -1, -1
    for y in range(cell_h):
        row = alpha[y * cell_w:(y + 1) * cell_w]
        s = row.lstrip(b"\x00")
        if not s:
            continue
        a = cell_w - len(s)
        b = len(row.rstrip(b"\x00")) - 1
        if a < x0:
            x0 = a
        if b > x1:
            x1 = b
        if y0 < 0:
            y0 = y
        y1 = y
    if x1 < 0:
        return Frame(cell_w, cell_h, baseline, 0, 0, 0, 0, b"")
    w, h = x1 - x0 + 1, y1 - y0 + 1
    stride = cell_w * 4
    parts = [bytes(bgra[(y0 + y) * stride + x0 * 4:(y0 + y) * stride + (x1 + 1) * 4]) for y in range(h)]
    return Frame(cell_w, cell_h, baseline, x0, y0, w, h, b"".join(parts))


class SpriteBank:
    def __init__(self, sprite_dir, loader):
        """loader(path, cell_w, cell_h, frames, scale) -> list of (w, h, premultiplied BGRA bytes)."""
        self.dir = sprite_dir
        self.loader = loader
        self.specs = {}           # name -> (frames, cell_w, cell_h, baseline)
        self.art_scale = 1.0
        self.scale = -1.0
        self.max_w = self.max_above = self.max_below = 0
        self._anims = {}
        with open(os.path.join(sprite_dir, "anims.txt"), encoding="utf-8") as f:
            for line in f:
                p = line.split()
                if not p or p[0].startswith("#"):
                    continue
                if p[0] == "artscale":
                    self.art_scale = float(p[1])
                    continue
                self.specs[p[0]] = (int(p[1]), int(p[2]), int(p[3]), int(p[4]))

    def has(self, name):
        return name in self.specs

    def set_scale(self, scale):
        if abs(scale - self.scale) < 0.001:
            return
        k = scale / self.art_scale
        anims = {}
        mw = ma = mb = 0
        for name, (n, cw, ch, base) in self.specs.items():
            cells = self.loader(os.path.join(self.dir, name + ".png"), cw, ch, n, k)
            b = int(round(base * k))
            frames = [trim(w, h, b, px) for (w, h, px) in cells]
            anims[name] = Anim(name, frames)
            f0 = frames[0]
            mw = max(mw, f0.cell_w)
            ma = max(ma, f0.baseline)
            mb = max(mb, f0.cell_h - f0.baseline)
        self._anims = anims
        self.max_w, self.max_above, self.max_below = mw, ma, mb
        self.scale = scale

    def get(self, name):
        a = self._anims.get(name)
        return a if a is not None else self._anims["idle"]


def scaled_size(cell_w, cell_h, k):
    return max(1, int(round(cell_w * k))), max(1, int(round(cell_h * k)))


def pillow_loader(path, cell_w, cell_h, frames, k):
    """Test-only loader (Linux): same output as the GDI+ loader, using Pillow."""
    from PIL import Image
    im = Image.open(path).convert("RGBA")
    w, h = scaled_size(cell_w, cell_h, k)
    out = []
    for i in range(frames):
        cell = im.crop((i * cell_w, 0, (i + 1) * cell_w, cell_h))
        cell = cell.convert("RGBa").resize((w, h), Image.LANCZOS)   # premultiplied resample
        r, g, b, a = cell.split()
        out.append((w, h, Image.merge("RGBA", (b, g, r, a)).tobytes()))
    return out
