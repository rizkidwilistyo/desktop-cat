# macOS only: checks that the Quartz sprite loader gives the same pixels as the Pillow
# loader the other tests use (same size, BGRA byte order, premultiplied alpha).
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from desktopcat.macos import quartz_loader  # noqa: E402
from desktopcat.sprites import pillow_loader  # noqa: E402

worst = 0
specs = {}
with open(os.path.join(ROOT, "Sprites", "anims.txt")) as f:
    for line in f:
        p = line.split()
        if p and not p[0].startswith("#") and p[0] != "artscale":
            specs[p[0]] = tuple(int(v) for v in p[1:4])
for name, k in (("idle", 4 / 3), ("walk", 1.0), ("happy", 0.25), ("sleep", 2.0)):
    n, cw, ch = specs[name]
    path = os.path.join(ROOT, "Sprites", name + ".png")
    q = quartz_loader(path, cw, ch, n, k)
    p = pillow_loader(path, cw, ch, n, k)
    assert len(q) == len(p) == n
    for i in (0, n // 2):
        (qw, qh, qb), (pw, ph, pb) = q[i], p[i]
        assert (qw, qh) == (pw, ph) and len(qb) == len(pb) == qw * qh * 4, (name, qw, qh, pw, ph, len(qb))
        # premultiplied: no colour channel above alpha
        bad = sum(1 for j in range(0, len(qb), 4) if max(qb[j], qb[j + 1], qb[j + 2]) > qb[j + 3] + 1)
        diff = sum(abs(x - y) for x, y in zip(qb, pb)) / len(qb)
        worst = max(worst, diff)
        print("%-6s k=%.2f frame %2d  %dx%d  mean |quartz-pillow| = %.2f  non-premultiplied px = %d"
              % (name, k, i, qw, qh, diff, bad))
        assert bad == 0
assert worst < 6, worst
print("OK")
