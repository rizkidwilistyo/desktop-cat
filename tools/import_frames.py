"""Import hand-made frame folders (e.g. idle/idle_001.png ...) into Sprites/.

Usage: python import_frames.py <folder with one subfolder per animation> <Sprites folder>

Each subfolder name is the animation name (idle, walk, run, blink, sleep, ...).
Frames are sorted by file name and must all be the same size. Each frame is
bottom-aligned on its paws, then the strip is cropped to the shared bounding box. The art is expected at the same
scale as Sprites/ (artscale 3, i.e. a sitting cat is about 205 px tall);
use --scale to resize if it isn't.
"""
import sys, os, glob
from PIL import Image
import numpy as np

src, out = sys.argv[1], sys.argv[2]
scale = float(sys.argv[sys.argv.index('--scale') + 1]) if '--scale' in sys.argv else 1.0
spec_path = os.path.join(out, 'anims.txt')
lines = open(spec_path).read().splitlines()

for d in sorted(os.listdir(src)):
    files = sorted(glob.glob(os.path.join(src, d, '*.png')))
    if not files: continue
    frames = [Image.open(f).convert('RGBA') for f in files]
    # drop stray specks (tiny detached blobs far from the cat), keep effect marks
    from scipy import ndimage as nd
    cleaned = []
    for f in frames:
        a = np.array(f)
        lab, n = nd.label(a[..., 3] > 8)
        if n > 1:
            sizes = nd.sum(np.ones(lab.shape), lab, range(1, n + 1))
            for j, sz in enumerate(sizes):
                if sz < 25: a[lab == j + 1] = 0
        cleaned.append(Image.fromarray(a, 'RGBA'))
    frames = cleaned
    if scale != 1.0:
        frames = [f.resize((round(f.width * scale), round(f.height * scale)), Image.LANCZOS) for f in frames]
    # bottom-align every frame on its paws (generated frames don't share a ground line);
    # horizontal positions are kept as drawn
    arr = []
    bottoms = [np.where((np.array(f)[..., 3] > 128).any(1))[0][-1] + 1 for f in frames]
    ground = max(bottoms)
    for f, b in zip(frames, bottoms):
        shifted = Image.new('RGBA', f.size)
        shifted.paste(f, (0, ground - b))
        arr.append(np.array(shifted))
    frames = [Image.fromarray(a, 'RGBA') for a in arr]
    alpha = np.max([a[..., 3] for a in arr], axis=0)
    ys, xs = np.where(alpha > 8)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), min(ys.max() + 1, ground + 6)
    baseline = ground - y0
    pad = 2
    W, H = (x1 - x0) + 2 * pad, (y1 - y0) + 2 * pad
    strip = Image.new('RGBA', (W * len(frames), H))
    for i, f in enumerate(frames):
        strip.paste(f.crop((x0, y0, x1, y1)), (i * W + pad, pad))
    strip.save(os.path.join(out, d + '.png'), optimize=True)
    entry = f"{d} {len(frames)} {W} {H} {baseline + pad}"
    lines = [l for l in lines if not l.startswith(d + ' ')] + [entry]
    print(entry)

open(spec_path, 'w').write('\n'.join(lines) + '\n')
