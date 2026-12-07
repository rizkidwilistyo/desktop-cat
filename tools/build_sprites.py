"""Rebuild Sprites/ from the 27 animation sheets (cat_<action>.jpg, 4x4 grid of 16 frames).

Usage: python build_sprites.py <folder with cat_*.jpg> <Sprites folder>
Needs: pip install pillow numpy scipy

1. cutout_sheets.py splits each sheet into 16 cells and removes the baked-in
   checkerboard / white / grey background (flood fill from the cell border, stopped
   by the cat's dark outline).
2. factors.json evens out the cat's size between sheets (each sheet was drawn at a
   slightly different zoom); everything is stored so a sitting cat is ~205 px tall.
3. import_frames.py bottom-aligns the frames on the paws and writes one strip per action.
"""
import sys, os, json, glob, shutil, subprocess, tempfile
from PIL import Image

here = os.path.dirname(os.path.abspath(__file__))
sheets, out = sys.argv[1], sys.argv[2]
tmp = tempfile.mkdtemp()
cut, scaled = os.path.join(tmp, 'cut'), os.path.join(tmp, 'scaled')
subprocess.run([sys.executable, os.path.join(here, 'cutout_sheets.py'), sheets, cut], check=True)
F = json.load(open(os.path.join(here, 'factors.json')))
G = 205 / 453  # idle sheet: sitting cat is 453 px tall in a 512 px cell
for name in sorted(os.listdir(cut)):
    k = F.get(name, 1.0) * G
    os.makedirs(os.path.join(scaled, name))
    for f in sorted(glob.glob(os.path.join(cut, name, '*.png'))):
        im = Image.open(f)
        im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS).save(os.path.join(scaled, name, os.path.basename(f)))
os.makedirs(out, exist_ok=True)
for f in glob.glob(os.path.join(out, '*.png')): os.remove(f)
open(os.path.join(out, 'anims.txt'), 'w').write('# name frames cellWidth cellHeight baselineY  (cells are laid out left to right in <name>.png)\nartscale 3\n')
subprocess.run([sys.executable, os.path.join(here, 'import_frames.py'), scaled, out], check=True)
shutil.rmtree(tmp)
