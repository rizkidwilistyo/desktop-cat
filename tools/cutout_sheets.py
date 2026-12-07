import sys, os, glob, json
from PIL import Image
import numpy as np
from scipy import ndimage as nd

def cell_cutout(c, sat_t=9, v_min=52, heart_fix=False):
    a = c.astype(np.int16)
    mx, mn = a.max(2), a.min(2)
    sat = mx - mn; v = a.mean(2)
    cand = (sat <= sat_t) & (v >= v_min)
    lab, n = nd.label(cand)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    bg = np.isin(lab, list(border))
    # enclosed flat gray pockets (gaps between legs/tail) that match background tones
    bgvals = v[bg]
    if bgvals.size:
        tones = np.unique(np.round(bgvals / 4) * 4)
        hist = np.bincount((bgvals / 4).astype(int), minlength=70)
        main = np.argsort(hist)[-2:] * 4  # up to two checker tones
        for j in range(1, n + 1):
            if j in border: continue
            m = lab == j
            area = m.sum()
            if area < 40: continue
            vv = v[m]
            near = np.min(np.abs(vv[:, None] - (main[None, :] + 2)), 1) < 9
            if near.mean() > 0.85 and vv.std() < 30 and sat[m].mean() < 5:
                bg |= m
    # second pass: tinted background patches (glow behind hearts/sparkles) touching the background
    # only outside the cat itself, so white fur at outline gaps is never touched
    labc, nc = nd.label(~bg)
    if nc:
        sizes_c = nd.sum(np.ones_like(bg), labc, range(1, nc + 1))
        cat = labc == (int(np.argmax(sizes_c)) + 1)
    else:
        cat = np.zeros_like(bg)
    cand2 = (sat <= 30) & (v >= 52) & ~bg & ~cat
    lab3, n3 = nd.label(cand2)
    touch = np.unique(lab3[nd.binary_dilation(bg) & cand2])
    touch = touch[touch > 0]
    if touch.size: bg |= np.isin(lab3, touch)
    fg = ~bg
    # heart bubbles sit on a tinted checker square: keep the saturated heart and its outline only
    if heart_fix:
        r_, g_, b_ = a[..., 0], a[..., 1], a[..., 2]
        pink = (sat >= 70) & (r_ > 180) & (r_ > b_) & (g_ < r_ - 40)
        pink[int(pink.shape[0] * 0.35):] = False
        labp, npk = nd.label(pink)
        if npk:
            sizes_p = nd.sum(np.ones_like(pink), labp, range(1, npk + 1))
            k = int(np.argmax(sizes_p)) + 1
            if sizes_p[k - 1] > 150:
                ys, xs = np.where(labp == k)
                y0, y1, x0, x1 = max(0, ys.min() - 22), ys.max() - 6, max(0, xs.min() - 22), xs.max() + 22
                heart = nd.binary_dilation(labp == k, iterations=5)
                box = np.zeros_like(fg); box[y0:y1, x0:x1] = True
                fg &= ~(box & ~heart)
    # keep only meaningful components (cat + attached props / effects), drop specks
    lab2, n2 = nd.label(fg)
    if n2 > 1:
        sizes = nd.sum(np.ones_like(fg), lab2, range(1, n2 + 1))
        keep = np.zeros(n2 + 1, bool); keep[1:] = sizes >= 60
        fg = keep[lab2]
    fg = nd.binary_fill_holes(fg) & ~(bg & ~nd.binary_fill_holes(fg)) | (fg)
    # soft edge: slight blur of the mask, 1 px
    alpha = nd.gaussian_filter(fg.astype(np.float32), 0.6)
    alpha = np.clip((alpha - 0.15) / 0.7, 0, 1)
    alpha[nd.binary_erosion(fg, iterations=1)] = 1
    rgb = c.copy()
    # pull edge colours from inside so the old background doesn't tint the rim
    inner = nd.binary_erosion(fg, iterations=1)
    if inner.any():
        idx = nd.distance_transform_edt(~inner, return_distances=False, return_indices=True)
        rim = fg & ~inner | (alpha > 0) & ~fg
        rgb[rim] = c[idx[0], idx[1]][rim]
    return np.dstack([rgb, (alpha * 255).astype(np.uint8)])

def split(path, inset=6):
    im = np.array(Image.open(path).convert('RGB'))
    H, W = im.shape[:2]; ch, cw = H // 4, W // 4
    cells = []
    for r in range(4):
        for col in range(4):
            cells.append(im[r * ch + inset:(r + 1) * ch - inset, col * cw + inset:(col + 1) * cw - inset])
    return cells

if __name__ == '__main__':
    src, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    for f in sys.argv[3:] or sorted(glob.glob(os.path.join(src, '*.jpg'))):
        name = os.path.basename(f)[4:-4] if os.path.basename(f).startswith('cat_') else os.path.basename(f)[:-4]
        cells = [cell_cutout(c, heart_fix=(name == 'happy' and 7 <= i <= 9)) for i, c in enumerate(split(f))]
        os.makedirs(os.path.join(out, name), exist_ok=True)
        for i, c in enumerate(cells):
            Image.fromarray(c, 'RGBA').save(os.path.join(out, name, f'{name}_{i+1:03d}.png'))
        print(name, flush=True)
