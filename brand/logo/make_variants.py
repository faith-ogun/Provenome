"""Make the Provenome logo variants from the main (cream) artwork.

Each pixel is modelled as a mix of the cream paper and one of two inks (navy, orange):
p = bg + a * (ink - bg). The ink with the smaller residual wins, and `a` becomes the
alpha. Every variant is then a recolour of those two ink layers, so all of them share
exactly the same edges and print texture.

Run from the repository root:
    python3 brand/logo/make_variants.py brand/logo/provenome-logo-main.png brand/logo assets/readme
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SRC = Path(sys.argv[1])
OUT = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)

CREAM = np.array([246, 212, 167], float)   # #F6D4A7, measured from the border
NAVY = np.array([46, 41, 90], float)       # #2E295A, median of navy ink
ORANGE = np.array([221, 97, 28], float)    # #DD611C, median of orange ink
WHITE = np.array([255, 255, 255], float)
BLACK = np.array([0, 0, 0], float)

im = np.asarray(Image.open(SRC).convert("RGB")).astype(float)
H, W, _ = im.shape


def project(ink):
    v = ink - CREAM
    a = ((im - CREAM) @ v) / (v @ v)
    a = np.clip(a, 0, 1)
    resid = np.linalg.norm(im - (CREAM + a[..., None] * v), axis=-1)
    return a, resid


a_n, r_n = project(NAVY)
a_o, r_o = project(ORANGE)
is_orange = r_o < r_n
a = np.where(is_orange, a_o, a_n)

# Flatten paper noise to 0 and solid ink to 1, keep the soft edges and speckle in between.
# The paper reads up to 0.12 against navy and 0.21 against orange, so each ink has its own floor.
LO = np.where(is_orange, 0.25, 0.14)
HI = 0.85
alpha = np.clip((a - LO) / (HI - LO), 0, 1)

# Orange pixels that are only faintly orange are anti-aliasing on navy edges; let navy take them.
is_orange &= a_o > 0.35

# Shapes: solid ink, joined across speckle. Anything below y=880 at its top is the name or tagline.
from scipy import ndimage as ndi
support = ndi.binary_dilation(a > 0.3, iterations=2)
lab, n = ndi.label(support)
sizes = ndi.sum(support, lab, range(1, n + 1))
tops = np.array([sl[0].start for sl in ndi.find_objects(lab)])
keep = sizes >= 12
is_word = keep & (tops >= 880)
is_mark = keep & (tops < 880)
mark_support = ndi.binary_dilation(np.isin(lab, np.where(is_mark)[0] + 1), iterations=3)
word_support = ndi.binary_dilation(np.isin(lab, np.where(is_word)[0] + 1), iterations=3)
alpha = alpha * (mark_support | word_support)


def compose(navy_to, orange_to, bg=None, mask=None):
    rgb = np.where(is_orange[..., None], orange_to, navy_to)
    al = alpha if mask is None else alpha * mask
    if bg is None:
        out = np.dstack([rgb, al * 255]).clip(0, 255).astype(np.uint8)
        return Image.fromarray(out, "RGBA")
    out = bg * (1 - al[..., None]) + rgb * al[..., None]
    return Image.fromarray(out.clip(0, 255).astype(np.uint8), "RGB")


def trim(img, pad):
    """Crop to the ink with `pad` pixels of margin (transparent or solid)."""
    al = np.asarray(img.convert("RGBA"))[..., 3] if img.mode == "RGBA" else None
    if al is None:
        return img
    ys, xs = np.where(al > 8)
    box = (max(xs.min() - pad, 0), max(ys.min() - pad, 0), min(xs.max() + pad + 1, W), min(ys.max() + pad + 1, H))
    return img.crop(box)


mark_mask = mark_support.astype(float)
word_mask = (word_support & ~mark_support).astype(float)
print(f"shapes kept: {int(is_mark.sum())} in the mark, {int(is_word.sum())} in the name and tagline")

files = {}

# 1. Full lockup
files["provenome-logo-transparent.png"] = trim(compose(NAVY, ORANGE), 40)
files["provenome-logo-black-on-white.png"] = compose(BLACK, BLACK, bg=WHITE)
files["provenome-logo-black-transparent.png"] = trim(compose(BLACK, BLACK), 40)
files["provenome-logo-white-transparent.png"] = trim(compose(WHITE, WHITE), 40)
files["provenome-logo-reversed-transparent.png"] = trim(compose(CREAM, ORANGE), 40)
files["provenome-logo-reversed-navy.png"] = compose(CREAM, ORANGE, bg=NAVY)

# 2. Mark only (the gnome, arc and sparkle)
files["provenome-mark-transparent.png"] = trim(compose(NAVY, ORANGE, mask=mark_mask), 24)
files["provenome-mark-reversed-transparent.png"] = trim(compose(CREAM, ORANGE, mask=mark_mask), 24)
files["provenome-mark-black-transparent.png"] = trim(compose(BLACK, BLACK, mask=mark_mask), 24)

# 3. Wordmark only (name and tagline)
files["provenome-wordmark-transparent.png"] = trim(compose(NAVY, ORANGE, mask=word_mask), 24)
files["provenome-wordmark-reversed-transparent.png"] = trim(compose(CREAM, ORANGE, mask=word_mask), 24)

# 4. Square icon: the whole mark centred on cream, for avatars and the Devpost thumbnail
mark = files["provenome-mark-transparent.png"]
for size in (1024, 512):
    canvas = Image.new("RGBA", (size, size), tuple(int(c) for c in CREAM) + (255,))
    m = mark.copy(); m.thumbnail((int(size * 0.84),) * 2, Image.LANCZOS)
    canvas.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    files[f"provenome-icon-{size}.png"] = canvas.convert("RGB")

# Favicons: the whole figure is mush below 64 px, so small sizes use the head (hat, glasses, smile).
head = Image.open(SRC).convert("RGB").crop((330, 40, 830, 540))
for size in (180, 64, 32):
    files[f"provenome-favicon-{size}.png"] = head.resize((size, size), Image.LANCZOS)

# 5. Horizontal lockup: mark on the left, wordmark on the right, for README banners and slides
def horizontal(navy_to, orange_to):
    mk = trim(compose(navy_to, orange_to, mask=mark_mask), 0)
    wd = trim(compose(navy_to, orange_to, mask=word_mask), 0)
    h = wd.height * 2.3
    mk = mk.resize((int(mk.width * h / mk.height), int(h)), Image.LANCZOS)
    gap = int(wd.height * 0.35)
    pad = 30
    out = Image.new("RGBA", (pad + mk.width + gap + wd.width + pad, pad + mk.height + pad), (0, 0, 0, 0))
    out.alpha_composite(mk, (pad, pad))
    out.alpha_composite(wd, (pad + mk.width + gap, pad + (mk.height - wd.height) // 2))
    return out

files["provenome-logo-horizontal-transparent.png"] = horizontal(NAVY, ORANGE)
files["provenome-logo-horizontal-reversed-transparent.png"] = horizontal(CREAM, ORANGE)

for name, img in files.items():
    img.save(OUT / name, optimize=True)
    print(f"{name:52s} {img.size[0]}x{img.size[1]} {img.mode}")

# README copies: the horizontal lockup, light and dark, at 2x a 560 px placement.
if len(sys.argv) > 3:
    readme = Path(sys.argv[3]); readme.mkdir(parents=True, exist_ok=True)
    for src_name, dst_name in [("provenome-logo-horizontal-transparent.png", "provenome-logo.png"),
                               ("provenome-logo-horizontal-reversed-transparent.png", "provenome-logo-reversed.png")]:
        img = files[src_name]
        img = img.resize((1120, round(img.height * 1120 / img.width)), Image.LANCZOS)
        img.save(readme / dst_name, optimize=True)
        print(f"{'README ' + dst_name:52s} {img.size[0]}x{img.size[1]} {img.mode}")
