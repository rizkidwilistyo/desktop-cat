import sys, time, random, collections
import os; ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
from desktopcat.sprites import SpriteBank, pillow_loader
from desktopcat.settings import Settings
from desktopcat.cat import Cat
from desktopcat.render import compose
from PIL import Image

class FakeNat:
    def __init__(s):
        s.cx, s.cy = 900, 600; s.win = [400, 500, 1300, 900]; s.open = True; s.fg = 42
    def cursor_pos(s): return (s.cx, s.cy)
    def monitor_at(s, x, y): return (0, 0, 1920, 1080), (0, 0, 1920, 1032)
    def idle_ms(s): return 0
    def foreground_root(s): return s.fg if s.open else 0
    def window_frame(s, h):
        if h != 42 or not s.open: return None
        return tuple(s.win)

t0 = time.time()
bank = SpriteBank(os.path.join(ROOT, "Sprites"), pillow_loader)
bank.set_scale(2.0)
print("load %.1fs max_w=%d above=%d below=%d" % (time.time() - t0, bank.max_w, bank.max_above, bank.max_below))
assert len(bank.specs) == 27, len(bank.specs)
nat = FakeNat(); cfg = Settings()
rng = random.Random(1)
cat = Cat(bank, cfg, nat, random.Random(2))
hist = collections.Counter()
dt = 1 / 60; dragging = False; drag_end = 0
for i in range(int(3600 / dt)):
    if rng.random() < 0.002: nat.cx = int(cat.x + rng.randint(-300, 300)); nat.cy = int(cat.y - rng.randint(20, 350))
    if rng.random() < 0.0005: cat.on_click()
    if rng.random() < 0.0002: cat.on_double_click()
    if rng.random() < 0.0003:
        for k in range(10): cat.on_pet(int(cat.x) + (15 if k % 2 == 0 else -15))
    if not dragging and rng.random() < 0.0002: dragging = True; drag_end = i + 90; cat.begin_drag(int(cat.x), int(cat.y) - 40)
    if dragging:
        cat.drag_to(int(cat.x) + 6, int(cat.y) - 43)
        if i >= drag_end: dragging = False; cat.end_drag()
    if rng.random() < 0.0003: nat.win[0] += 80; nat.win[2] += 80; nat.win[1] -= 30
    if rng.random() < 0.0001: nat.open = not nat.open
    if rng.random() < 0.0001: cat.come_here()
    if rng.random() < 0.00005: cat.nap()
    if rng.random() < 0.00005: cat.play_now()
    cat.update(dt, nat.cx, nat.cy)
    if not cat.is_dragged and not (0 <= cat.x <= 1920 and -500 <= cat.y <= 1032.5):
        raise SystemExit("out of bounds t=%.1f %s %s %s" % (i * dt, cat.x, cat.y, cat.anim.name))
    assert 0 <= cat.frame_index < cat.anim.count
    hist[cat.anim.name] += dt
for k, v in sorted(hist.items(), key=lambda kv: -kv[1]): print("%-15s %5.1f%%" % (k, v / 36))
print("sim %.1fs" % (time.time() - t0))

# render check: compose a lineup of frames both directions on the canvas, like the window does
import math
s = bank.scale; pad = int(math.ceil(4 * s))
cw = bank.max_w + pad * 2; ch = bank.max_above + bank.max_below + pad
ax, ay = cw // 2, ch - bank.max_below - int(math.ceil(2 * s))
names = ["idle", "walk", "run", "sleep", "jump", "climb", "happy", "hiding"]
sheet = Image.new("RGBA", (cw * len(names), ch * 2), (90, 140, 200, 255))
for j, n in enumerate(names):
    for row, flip in enumerate((False, True)):
        buf = bytearray(cw * ch * 4)
        compose(memoryview(buf), cw, ch, bank.get(n).frames[5], ax, ay, flip)
        b, g, r, a = Image.frombytes("RGBA", (cw, ch), bytes(buf)).split()
        im = Image.merge("RGBa", (r, g, b, a)).convert("RGBA")
        sheet.alpha_composite(im, (j * cw, row * ch))
sheet.save(os.path.join(ROOT, "tests", "render_check.png"))
print("OK")
