"""Procedurally paint 2D textures (rug, newspaper clippings, notes, notebook pages, VU meter) with PIL. Deterministic."""
import os, random, math
from PIL import Image, ImageDraw, ImageFont, ImageFilter
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
OUT = os.path.join(R, "images"); FONTS = os.path.join(R, "fonts")
os.makedirs(OUT, exist_ok=True)
rnd = random.Random(7)
def F(name, size): return ImageFont.truetype(os.path.join(FONTS, name), size)

# ---------------- Oriental rug ----------------
def rug():
    W, H = 2048, 1400
    im = Image.new("RGB", (W, H), (120, 18, 22)); d = ImageDraw.Draw(im)
    navy, red, gold, cream, dred = (22, 28, 52), (140, 22, 26), (196, 150, 70), (220, 200, 160), (88, 12, 16)
    # borders
    for i, (c, w) in enumerate([(navy, 0), (gold, 40), (navy, 56), (red, 150), (gold, 170), (dred, 186)]):
        d.rectangle([w, w, W - w, H - w], fill=c)
    # border motifs
    for x in range(80, W - 80, 64):
        for y in (98, H - 98):
            d.ellipse([x - 18, y - 18, x + 18, y + 18], fill=red); d.ellipse([x - 8, y - 8, x + 8, y + 8], fill=gold)
    for y in range(80, H - 80, 64):
        for x in (98, W - 98):
            d.ellipse([x - 18, y - 18, x + 18, y + 18], fill=red); d.ellipse([x - 8, y - 8, x + 8, y + 8], fill=gold)
    # field pattern
    for x in range(240, W - 240, 90):
        for y in range(240, H - 240, 90):
            d.polygon([(x, y - 22), (x + 22, y), (x, y + 22), (x - 22, y)], fill=(110, 16, 20))
            d.point([(x, y)], fill=gold)
            d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(170, 120, 60))
    # central medallion
    cx, cy = W // 2, H // 2
    for r, c in [(420, navy), (400, gold), (380, red), (300, cream), (285, navy), (200, red), (120, gold), (90, navy), (40, gold)]:
        d.polygon([(cx + r * 1.3 * math.cos(a) * (1 + 0.15 * math.cos(8 * a)), cy + r * 0.8 * math.sin(a) * (1 + 0.15 * math.cos(8 * a)))
                   for a in [i * math.pi / 90 for i in range(180)]], fill=c)
    for k in range(16):
        a = k * math.pi / 8; x, y = cx + 340 * math.cos(a) * 1.3, cy + 340 * math.sin(a) * 0.8
        d.ellipse([x - 22, y - 22, x + 22, y + 22], fill=gold); d.ellipse([x - 10, y - 10, x + 10, y + 10], fill=red)
    # corners
    for (x, y) in [(186, 186), (W - 186, 186), (186, H - 186), (W - 186, H - 186)]:
        d.pieslice([x - 260, y - 260, x + 260, y + 260], 0, 360, fill=None)
        d.ellipse([x - 120, y - 120, x + 120, y + 120], fill=navy); d.ellipse([x - 80, y - 80, x + 80, y + 80], fill=gold)
        d.ellipse([x - 50, y - 50, x + 50, y + 50], fill=red)
    # wool noise + wear
    noise = Image.effect_noise((W, H), 40).convert("RGB")
    im = Image.blend(im, Image.composite(im, noise, Image.new("L", (W, H), 200)), 0.25)
    im = im.filter(ImageFilter.GaussianBlur(1.2))
    im.save(os.path.join(OUT, "rug.png"))

# ---------------- Newspaper clippings ----------------
def lorem(n):
    words = "the island tea estate colombo harbour monsoon trade ministry railway kandy planters council governor mail steamer reports week coast market prices season rains district".split()
    return " ".join(rnd.choice(words) for _ in range(n))
def newspaper(fname, headline, sub, size=(900, 1200), age=(214, 200, 168)):
    W, H = size; im = Image.new("RGB", size, age); d = ImageDraw.Draw(im)
    d.text((W // 2, 40), "THE CEYLON OBSERVER", font=F("IMFellEnglishSC-Regular.ttf", 54), fill=(30, 26, 22), anchor="mt")
    d.line([(30, 110), (W - 30, 110)], fill=(30, 26, 22), width=3); d.line([(30, 118), (W - 30, 118)], fill=(30, 26, 22), width=1)
    d.text((40, 124), "COLOMBO, 1948", font=F("OldStandardTT-Regular.ttf", 22), fill=(40, 34, 30))
    d.text((W // 2, 160), headline, font=F("OldStandardTT-Bold.ttf", int(170 * 7 / max(7, len(headline)))), fill=(20, 18, 16), anchor="mt")
    d.text((W // 2, 360), sub, font=F("OldStandardTT-Bold.ttf", 40), fill=(30, 26, 22), anchor="mt")
    # photo box
    d.rectangle([40, 430, W // 2 - 20, 760], fill=(120, 110, 95)); d.rectangle([60, 450, W // 2 - 40, 740], fill=(150, 138, 118))
    for _ in range(60):
        x, y = rnd.randint(70, W // 2 - 60), rnd.randint(460, 720); d.ellipse([x, y, x + 30, y + 30], fill=(100 + rnd.randint(0, 40),) * 3)
    fnt = F("OldStandardTT-Regular.ttf", 19)
    for col, x0 in enumerate([W // 2, 40, W // 2 + 20]):
        y0 = 430 if col == 0 else 780
        if col == 0: x0 = W // 2 + 10
        for y in range(y0, H - 40, 26):
            if col == 2 and x0 < W // 2: continue
            d.text((x0, y), lorem(7)[:46], font=fnt, fill=(50, 44, 38))
    im = Image.blend(im, Image.effect_noise(size, 30).convert("RGB"), 0.08)
    # stains / vignette
    v = Image.new("L", size, 0); vd = ImageDraw.Draw(v); vd.ellipse([-W * 0.2, -H * 0.2, W * 1.2, H * 1.2], fill=255)
    v = v.filter(ImageFilter.GaussianBlur(120)); dark = Image.new("RGB", size, (120, 90, 50))
    im = Image.composite(im, dark, v)
    im.save(os.path.join(OUT, fname))

def note(fname, lines, color=(236, 222, 170), size=(500, 500)):
    im = Image.new("RGB", size, color); d = ImageDraw.Draw(im)
    for i, l in enumerate(lines): d.text((30, 40 + i * 70), l, font=F("IMFellEnglishSC-Regular.ttf", 46), fill=(40, 40, 90))
    im = Image.blend(im, Image.effect_noise(size, 25).convert("RGB"), 0.06); im.save(os.path.join(OUT, fname))

def notebook(fname):
    W, H = 1000, 700; im = Image.new("RGB", (W, H), (238, 228, 200)); d = ImageDraw.Draw(im)
    for y in range(60, H, 34): d.line([(0, y), (W, y)], fill=(170, 180, 200), width=2)
    d.line([(W // 2, 0), (W // 2, H)], fill=(150, 130, 110), width=6)
    f = F("IMFellEnglishSC-Regular.ttf", 30)
    txt = ["Ep 01 - CapLanthe", "- intro: island of cap", "- tea, trains & lies", "- listener Qs", "", "outro ->"]
    for i, l in enumerate(txt): d.text((40, 30 + i * 68), l, font=f, fill=(30, 30, 80))
    for i in range(7):
        d.line([(W // 2 + 40, 92 + i * 68), (W // 2 + 40 + rnd.randint(200, 420), 92 + i * 68)], fill=(40, 40, 90), width=3)
    im.save(os.path.join(OUT, fname))

def vu(fname):
    W, H = 400, 260; im = Image.new("RGB", (W, H), (236, 214, 150)); d = ImageDraw.Draw(im)
    cx, cy = W // 2, H + 40
    for i in range(21):
        a = math.radians(-50 + i * 5); r1, r2 = 230, 250 if i % 5 else 262
        col = (190, 30, 20) if i > 14 else (30, 26, 20)
        d.line([(cx + r1 * math.sin(a), cy - r1 * math.cos(a)), (cx + r2 * math.sin(a), cy - r2 * math.cos(a))], fill=col, width=4)
    d.arc([cx - 240, cy - 240, cx + 240, cy + 240], 220, 320, fill=(30, 26, 20), width=3)
    d.text((cx, H - 70), "VU", font=F("OldStandardTT-Bold.ttf", 40), fill=(30, 26, 20), anchor="mm")
    im.save(os.path.join(OUT, fname))

rug()
newspaper("news_ceylon.png", "CEYLON", "ISLAND HAILS NEW DAWN")
newspaper("news_2.png", "TEA BOOM", "Estates report record season", size=(800, 1000), age=(220, 210, 180))
newspaper("news_3.png", "RAILWAY", "Up-country line extended", size=(700, 900), age=(205, 190, 150))
note("note_1.png", ["Ep.01", "lies only", "-> intro"])
note("note_2.png", ["guest?", "Kandy trip", "story!!"], color=(240, 240, 225))
note("note_3.png", ["CAP", "check", "facts lol"], color=(250, 210, 160))
notebook("notebook.png"); vu("vu.png")
print("textures done")

# ---------------- Rainy dusk city seen through the window ----------------
def city():
    W, H = 1400, 1600; im = Image.new("RGB", (W, H)); d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        top, mid, bot = (22, 30, 62), (70, 70, 110), (150, 100, 90)
        c = [int(top[i] + (mid[i] - top[i]) * min(1, t / 0.55)) if t < 0.55 else int(mid[i] + (bot[i] - mid[i]) * (t - 0.55) / 0.45) for i in range(3)]
        d.line([(0, y), (W, y)], fill=tuple(c))
    r = random.Random(3)
    for layer, (base, col, wl) in enumerate([(700, (40, 42, 70), 0.25), (850, (28, 28, 48), 0.45), (1000, (16, 16, 28), 0.6)]):
        x = -50
        while x < W:
            bw = r.randint(80, 220); bh = r.randint(150, 650) + layer * 60
            top = base + 300 - bh
            d.rectangle([x, top, x + bw, H], fill=col)
            if r.random() < 0.3: d.rectangle([x + bw // 2 - 4, top - 60, x + bw // 2 + 4, top], fill=col)
            for wy in range(top + 20, H, 28):
                for wx in range(x + 10, x + bw - 14, 22):
                    if r.random() < wl:
                        cc = r.choice([(255, 190, 110), (255, 210, 140), (240, 170, 90), (200, 210, 255)])
                        k = 0.4 + 0.6 * r.random(); d.rectangle([wx, wy, wx + 9, wy + 13], fill=tuple(int(v * k) for v in cc))
            x += bw + r.randint(0, 20)
    # street glow bokeh
    glow = Image.new("RGB", (W, H)); gd = ImageDraw.Draw(glow)
    for _ in range(90):
        x, y = r.randint(0, W), r.randint(1150, H); s = r.randint(10, 40)
        gd.ellipse([x - s, y - s, x + s, y + s], fill=r.choice([(255, 170, 80), (255, 120, 60), (255, 220, 160), (120, 160, 255)]))
    glow = glow.filter(ImageFilter.GaussianBlur(14))
    from PIL import ImageChops
    im = ImageChops.add(im, glow)
    im = im.filter(ImageFilter.GaussianBlur(3.5))
    im.save(os.path.join(OUT, "city_dusk.png"))
city(); print("city done")
