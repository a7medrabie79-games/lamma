#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
El Faris El Abyad - video template engine.
Usage: python3 render.py CONFIG.json [--audio VOICE.mp3] [--fast]
Reads a JSON config (see README.md), renders frames, encodes mp4 via ffmpeg.
Rules baked in: logo intro on white, top-left watermark, no source lines.
"""
import json, math, os, subprocess, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
RED = (200, 16, 46)
DARK = (13, 13, 18)
WHITE = (255, 255, 255)
FD = "/usr/share/fonts/truetype/noto/"
AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"

def arnum(n):
    return "".join(AR_DIGITS[int(c)] for c in str(n))

def F(name, size):
    return ImageFont.truetype(FD + name, size, layout_engine=ImageFont.Layout.RAQM)

KUFI_BLACK = lambda s: F("NotoKufiArabic-Black.ttf", s)
KUFI_BOLD = lambda s: F("NotoKufiArabic-Bold.ttf", s)
SANS_BOLD = lambda s: F("NotoSansArabic-Bold.ttf", s)
SANS_SEMI = lambda s: F("NotoSansArabic-SemiBold.ttf", s)
LATIN_BOLD = lambda s: F("NotoSans-Bold.ttf", s)


class Engine:
    def __init__(self, cfg, fast=False):
        self.W = cfg.get("width", 1080)
        self.H = cfg.get("height", 1920)
        self.fps = cfg.get("fps", 12 if fast else 24)
        self.ZMAX = 1.18
        self.xfade = max(2, int(0.33 * self.fps))
        logo_path = cfg.get("logo", os.path.join(HERE, "assets", "logo_circle.png"))
        self.logo = Image.open(logo_path)
        self.photos = [self._prep(p) for p in cfg.get("photos", [])]
        self.scenes_cfg = cfg["scenes"]
        self.layer_cache = {}

    # ---------- helpers ----------
    def _prep(self, path):
        img = ImageOps.exif_transpose(Image.open(path))
        s = max(self.W / img.width, self.H / img.height) * self.ZMAX
        return img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)

    def text(self, s, font, fill, stroke_w=0, stroke_fill=None, shadow=None):
        key = (s, font.path, font.size, str(fill), stroke_w, str(stroke_fill), str(shadow))
        if key in self.layer_cache:
            return self.layer_cache[key]
        probe = Image.new("RGBA", (10, 10))
        d = ImageDraw.Draw(probe)
        bbox = d.textbbox((0, 0), s, font=font, direction="rtl", language="ar",
                          stroke_width=stroke_w)
        pad = stroke_w * 2 + 40
        w, h = bbox[2] - bbox[0] + pad * 2, bbox[3] - bbox[1] + pad * 2
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        x, y = pad - bbox[0], pad - bbox[1]
        if shadow:
            sx, sy, sc, sblur = shadow
            sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(sh).text((x + sx, y + sy), s, font=font, fill=sc,
                                    direction="rtl", language="ar",
                                    stroke_width=stroke_w, stroke_fill=sc)
            img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(sblur)))
            d = ImageDraw.Draw(img)
        d.text((x, y), s, font=font, fill=fill, direction="rtl", language="ar",
               stroke_width=stroke_w, stroke_fill=stroke_fill)
        self.layer_cache[key] = img
        return img

    def fit(self, s, fontfn, start, max_w, **kw):
        size = start
        while size > 30:
            layer = self.text(s, fontfn(size), **kw)
            if layer.width <= max_w:
                return layer
            size -= 4
        return layer

    @staticmethod
    def eo(t):
        t = min(1.0, max(0.0, t))
        return 1 - (1 - t) ** 3

    @staticmethod
    def eb(t):
        c = 1.70158
        t = min(1.0, max(0.0, t))
        return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2

    def place(self, base, layer, cx, cy, alpha=1.0, scale=1.0):
        if alpha <= 0:
            return
        if scale != 1.0:
            layer = layer.resize((max(1, int(layer.width * scale)),
                                  max(1, int(layer.height * scale))), Image.LANCZOS)
        if alpha < 1.0:
            layer = layer.copy()
            layer.putalpha(layer.getchannel("A").point(lambda p: int(p * alpha)))
        base.paste(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)), layer)

    def kb(self, photo, zoom, dx=0.0, dy=0.0):
        cw, ch = int(self.W * self.ZMAX / zoom), int(self.H * self.ZMAX / zoom)
        cx = photo.width / 2 + dx * photo.width
        cy = photo.height / 2 + dy * photo.height
        x0 = int(min(max(cx - cw / 2, 0), photo.width - cw))
        y0 = int(min(max(cy - ch / 2, 0), photo.height - ch))
        return photo.crop((x0, y0, x0 + cw, y0 + ch)).resize((self.W, self.H),
                                                             Image.BILINEAR)

    def scrim(self, img, top=170, bottom=210):
        img = img.convert("RGBA")
        g = Image.new("L", (1, self.H))
        for y in range(self.H):
            t = y / self.H
            g.putpixel((0, y), int(top + (bottom - top) * t))
        grad = Image.merge("RGBA", (Image.new("L", (self.W, self.H), 0),) * 3 +
                           (g.resize((self.W, self.H)),))
        return Image.alpha_composite(img, grad).convert("RGB")

    def halo(self, d, strength=1.0):
        img = Image.new("RGBA", (d, d), (0, 0, 0, 0))
        px = img.load()
        c = (d - 1) / 2
        for yy in range(d):
            for xx in range(0, d, 4):
                r = math.hypot(xx - c, yy - c) / c
                a = max(0.0, 1.0 - r)
                val = int(150 * strength * a * a)
                for k in range(4):
                    if xx + k < d:
                        px[xx + k, yy] = (RED[0], RED[1], RED[2], val)
        return img.filter(ImageFilter.GaussianBlur(d // 20))

    def plate(self, w, h, fill, border=None):
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        dr.rounded_rectangle([0, 0, w - 1, h - 1], radius=26, fill=fill,
                             outline=border, width=3 if border else 1)
        return img

    def watermark(self, base, alpha=1.0):
        b = self.logo.resize((96, 96), Image.LANCZOS)
        if alpha < 1.0:
            b = b.copy()
            b.putalpha(b.getchannel("A").point(lambda p: int(p * alpha)))
        base.paste(b, (40, 44), b)

    def photo_bg(self, sc, lf, n, scrim_top=170, scrim_bottom=210):
        idx = sc.get("photo", 0)
        z0, z1 = sc.get("zoom", [1.0, 1.10])
        z = z0 + (z1 - z0) * (lf / max(1, n))
        return self.scrim(self.kb(self.photos[idx], z, sc.get("dx", 0.0),
                                  sc.get("dy", 0.0)), scrim_top, scrim_bottom)

    # ---------- scenes ----------
    def scene_intro(self, sc, lf, n):
        base = Image.new("RGB", (self.W, self.H), WHITE)
        dr = ImageDraw.Draw(base)
        dr.rectangle([0, 0, self.W, 26], fill=RED)
        dr.rectangle([0, self.H - 26, self.W, self.H], fill=RED)
        pulse = 1 + 0.04 * math.sin(lf / max(3, self.fps / 4))
        self.place(base, self.halo(700, 0.9), self.W / 2, self.H / 2, scale=pulse)
        t = self.eb(min(1, lf / (0.6 * self.fps)))
        self.place(base, self.logo.resize((420, 420), Image.LANCZOS),
                   self.W / 2, self.H / 2, alpha=self.eo(lf / (0.4 * self.fps)),
                   scale=0.7 + 0.3 * t)
        return base

    def scene_hook(self, sc, lf, n):
        base = self.photo_bg(sc, lf, n).convert("RGBA")
        t = self.eo(min(1, lf / (0.4 * self.fps)))
        sx = int(self.W + 200 - (self.W + 500) * t)
        slash = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        ImageDraw.Draw(slash).polygon([(sx, 0), (sx + 150, 0), (sx - 250, self.H),
                                       (sx - 400, self.H)], fill=(200, 16, 46, 90))
        base = Image.alpha_composite(base, slash).convert("RGB")
        if "kicker" in sc and lf >= 0.15 * self.fps:
            kick = self.text(sc["kicker"], SANS_BOLD(56), (255, 210, 216))
            self.place(base, kick, self.W / 2, sc.get("ky", 660),
                       alpha=self.eo((lf - 0.15 * self.fps) / (0.5 * self.fps)))
        if lf >= 0.3 * self.fps:
            hook = self.fit(sc["text"], KUFI_BLACK, 120, self.W - 120, fill=WHITE,
                            stroke_w=3, stroke_fill=(20, 20, 26),
                            shadow=(0, 8, (200, 16, 46, 220), 14))
            t = (lf - 0.3 * self.fps) / (0.6 * self.fps)
            self.place(base, hook, self.W / 2, sc.get("ty", 900),
                       alpha=min(1, t * 1.4), scale=0.6 + 0.4 * self.eb(t))
        self.watermark(base, alpha=self.eo(lf / (0.6 * self.fps)))
        return base

    def scene_titlecard(self, sc, lf, n):
        base = self.photo_bg(sc, lf, n, 190, 230)
        if "kicker" in sc:
            kick = self.text(sc["kicker"], SANS_BOLD(54), (255, 210, 216))
            self.place(base, kick, self.W / 2, 700, alpha=self.eo(lf / (0.5 * self.fps)))
        title = self.fit(sc["text"], KUFI_BLACK, 110, self.W - 120, fill=WHITE,
                         stroke_w=3, stroke_fill=(20, 20, 26),
                         shadow=(0, 8, (200, 16, 46, 220), 14))
        t = max(0, (lf - 0.2 * self.fps) / (0.6 * self.fps))
        self.place(base, title, self.W / 2, 900, alpha=min(1, t * 1.4),
                   scale=0.7 + 0.3 * self.eb(t))
        if "sub" in sc and lf >= 0.5 * self.fps:
            sub = self.fit(sc["sub"], SANS_SEMI, 52, self.W - 200, fill=(235, 235, 240))
            self.place(base, sub, self.W / 2, 1030,
                       alpha=self.eo((lf - 0.5 * self.fps) / (0.5 * self.fps)))
        self.watermark(base, alpha=self.eo(lf / (0.6 * self.fps)))
        return base

    def scene_matchcard(self, sc, lf, n):
        base = Image.new("RGB", (self.W, self.H), DARK)
        dr = ImageDraw.Draw(base)
        step = 260
        off = lf * (6 * 24 // self.fps)
        for i in range(-self.H, self.W + self.H, step):
            x = (i + int(off)) % (self.W + self.H) - self.H
            dr.polygon([(x, 0), (x + 90, 0), (x + 90 + self.H // 3, self.H),
                        (x + self.H // 3, self.H)], fill=(26, 26, 34))
        dr.polygon([(0, self.H - 340), (self.W, self.H - 560), (self.W, self.H - 380),
                    (0, self.H - 160)], fill=(56, 16, 26))
        fps = self.fps
        if "comp" in sc:
            comp = self.text(sc["comp"], SANS_SEMI(46), (235, 235, 240))
            self.place(base, comp, self.W / 2, 430, alpha=self.eo(lf / (0.6 * fps)))
        ta = self.fit(sc["team_a"], KUFI_BLACK, 92, 560, fill=WHITE)
        tb = self.fit(sc["team_b"], KUFI_BLACK, 72, 620, fill=WHITE)
        pa = self.plate(620, 170, (200, 16, 46, 235))
        pb = self.plate(700, 150, (18, 18, 26, 235), border=(255, 255, 255, 110))
        t1 = self.eb((lf - 0.33 * fps) / (0.66 * fps))
        self.place(base, pa, self.W / 2 + (1 - t1) * 500, 780)
        if t1 > 0.02:
            self.place(base, ta, self.W / 2 + (1 - t1) * 500, 772, alpha=min(1, t1 * 1.5))
        t2 = self.eb((lf - 0.75 * fps) / (0.66 * fps))
        self.place(base, pb, self.W / 2 - (1 - t2) * 500, 1010)
        if t2 > 0.02:
            self.place(base, tb, self.W / 2 - (1 - t2) * 500, 1002, alpha=min(1, t2 * 1.5))
        if lf >= 1.1 * fps:
            pulse = 1 + 0.05 * math.sin((lf - 1.1 * fps) / (fps / 5))
            badge = Image.new("RGBA", (150, 150), (0, 0, 0, 0))
            ImageDraw.Draw(badge).ellipse([4, 4, 146, 146], fill=RED, outline=WHITE,
                                          width=5)
            vs = self.text("VS", LATIN_BOLD(70), WHITE)
            a = self.eo((lf - 1.1 * fps) / (0.4 * fps))
            self.place(base, badge, self.W / 2, 895, alpha=a, scale=pulse)
            self.place(base, vs, self.W / 2, 888, alpha=a, scale=pulse)
        if "time" in sc and lf >= 1.6 * fps:
            a = self.eo((lf - 1.6 * fps) / (0.6 * fps))
            pt = self.plate(860, 110, (18, 18, 26, 235), border=(200, 16, 46, 220))
            tm = self.fit(sc["time"], SANS_BOLD, 52, 800, fill=WHITE)
            self.place(base, pt, self.W / 2, 1330, alpha=a)
            self.place(base, tm, self.W / 2, 1324, alpha=a)
            if "sub" in sc:
                sb = self.fit(sc["sub"], SANS_SEMI, 44, self.W - 200,
                              fill=(220, 220, 228))
                self.place(base, sb, self.W / 2, 1440, alpha=a * 0.9)
        self.watermark(base)
        return base

    def scene_panels(self, sc, lf, n):
        base = self.photo_bg(sc, lf, n, 190, 230)
        fps = self.fps
        head = self.fit(sc["header"], KUFI_BLACK, 86, self.W - 140, fill=WHITE,
                        shadow=(0, 6, (0, 0, 0, 200), 10))
        self.place(base, head, self.W / 2, 470, alpha=self.eo(lf / (0.6 * fps)))
        items = sc["items"]
        gap = n * 0.09
        start0 = n * 0.10
        for i, txt in enumerate(items):
            st = start0 + i * gap
            if lf < st:
                continue
            num = arnum(i + 1)
            pnl = self._panel(num, self.fit(txt, SANS_BOLD, 50, 700, fill=WHITE))
            t = self.eo((lf - st) / (0.6 * fps))
            img = pnl.copy()
            img.putalpha(img.getchannel("A").point(lambda p: int(p * t)))
            y = 700 + i * 200
            base.paste(img, (int((self.W - img.width) / 2 + (1 - t) * 320),
                             y - img.height // 2), img)
        self.watermark(base)
        return base

    def _panel(self, num, txt_layer):
        w, h = 940, 160
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        dr.rounded_rectangle([0, 0, w - 1, h - 1], radius=28, fill=(13, 13, 18, 208))
        dr.rounded_rectangle([w - 12, 18, w - 2, h - 18], radius=5, fill=RED)
        dr.ellipse([w - 128, h / 2 - 44, w - 40, h / 2 + 44], fill=RED)
        dr.text((w - 84, h / 2 - 4), num, font=KUFI_BLACK(52), fill=WHITE, anchor="mm",
                direction="rtl", language="ar")
        img.paste(txt_layer, (w - 160 - txt_layer.width, int(h / 2 - txt_layer.height / 2)),
                  txt_layer)
        return img

    def scene_newscards(self, sc, lf, n):
        base = self.photo_bg(sc, lf, n, 190, 235)
        fps = self.fps
        head = self.fit(sc["header"], KUFI_BLACK, 88, self.W - 140, fill=WHITE,
                        shadow=(0, 6, (0, 0, 0, 200), 10))
        self.place(base, head, self.W / 2, 430, alpha=self.eo(lf / (0.6 * fps)))
        items = sc["items"]
        per = (n - 0.6 * fps) / max(1, len(items))
        for i, it in enumerate(items):
            st = 0.6 * fps + i * per
            en = st + per
            if not (st <= lf < en):
                continue
            lin = lf - st
            card = self._newscard(it)
            t_in = self.eo(lin / (0.4 * fps))
            t_out = min(1, max(0, (en - lf) / (0.3 * fps)))
            a = min(t_in, t_out)
            img = card.copy()
            img.putalpha(img.getchannel("A").point(lambda p: int(p * a)))
            base.paste(img, (int((self.W - img.width) / 2), 620), img)
        self.watermark(base)
        return base

    def _newscard(self, it):
        w, h = 940, 560
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        dr.rounded_rectangle([0, 0, w - 1, h - 1], radius=32, fill=(13, 13, 18, 215))
        dr.rounded_rectangle([w - 12, 20, w - 2, h - 20], radius=5, fill=RED)
        title = self.fit(it["title"], KUFI_BOLD, 64, w - 140, fill=WHITE)
        img.paste(title, ((w - title.width) // 2, 70), title)
        if it.get("sub"):
            sub = self.fit(it["sub"], SANS_SEMI, 46, w - 160, fill=(225, 225, 232))
            img.paste(sub, ((w - sub.width) // 2, 90 + title.height), sub)
        if it.get("tag"):
            tag = self.text(it["tag"], SANS_BOLD(40), WHITE)
            pill = Image.new("RGBA", (tag.width + 60, 76), (0, 0, 0, 0))
            ImageDraw.Draw(pill).rounded_rectangle([0, 0, pill.width - 1, 75],
                                                   radius=38, fill=RED)
            pill.paste(tag, (30, int(38 - tag.height / 2)), tag)
            img.paste(pill, ((w - pill.width) // 2, h - 120), pill)
        return img

    def scene_captions(self, sc, lf, n):
        base = self.photo_bg(sc, lf, n, 150, 245)
        fps = self.fps
        lines = sc["lines"]
        per = n / max(1, len(lines))
        i = min(len(lines) - 1, int(lf / per))
        lin = lf - i * per
        txt = self.fit(lines[i], KUFI_BOLD, 68, self.W - 200, fill=WHITE,
                       stroke_w=2, stroke_fill=(15, 15, 20),
                       shadow=(0, 6, (0, 0, 0, 210), 12))
        a_in = self.eo(lin / (0.35 * fps))
        a_out = min(1, max(0, (per - lin) / (0.3 * fps))) if i < len(lines) - 1 else 1.0
        self.place(base, txt, self.W / 2, 1350, alpha=min(a_in, a_out))
        bar_w = int((self.W - 240) * min(1, lf / n))
        dr = ImageDraw.Draw(base)
        dr.rounded_rectangle([120, 1540, self.W - 120, 1552], radius=6,
                             fill=(255, 255, 255, 60) if False else (70, 70, 80))
        if bar_w > 0:
            dr.rounded_rectangle([120, 1540, 120 + bar_w, 1552], radius=6, fill=RED)
        self.watermark(base)
        return base

    def scene_endcard(self, sc, lf, n):
        base = Image.new("RGB", (self.W, self.H), WHITE)
        dr = ImageDraw.Draw(base)
        dr.rectangle([0, 0, self.W, 26], fill=RED)
        dr.rectangle([0, self.H - 26, self.W, self.H], fill=RED)
        fps = self.fps
        pulse = 1 + 0.05 * math.sin(lf / (fps / 4))
        self.place(base, self.halo(760, 0.8 + 0.2 * math.sin(lf / (fps / 4))),
                   self.W / 2, 760, scale=pulse)
        self.place(base, self.logo.resize((360, 360), Image.LANCZOS),
                   self.W / 2, 760, alpha=self.eo(lf / (0.5 * fps)),
                   scale=0.7 + 0.3 * self.eb(lf / (0.6 * fps)))
        if "question" in sc and lf >= 0.4 * fps:
            q = self.fit(sc["question"], KUFI_BLACK, 104, self.W - 140, fill=DARK)
            self.place(base, q, self.W / 2, 1200,
                       alpha=self.eo((lf - 0.4 * fps) / (0.5 * fps)))
        if "cta" in sc and lf >= 0.8 * fps:
            cta = self.fit(sc["cta"], SANS_BOLD, 56, self.W - 200, fill=RED)
            self.place(base, cta, self.W / 2, 1320,
                       alpha=self.eo((lf - 0.8 * fps) / (0.5 * fps)))
        self.watermark(base)
        return base

    SCENE_FN = {
        "intro": scene_intro,
        "hook": scene_hook,
        "titlecard": scene_titlecard,
        "matchcard": scene_matchcard,
        "panels": scene_panels,
        "newscards": scene_newscards,
        "captions": scene_captions,
        "endcard": scene_endcard,
    }

    # ---------- render ----------
    def build_timeline(self):
        tl = []
        f = 0
        for sc in self.scenes_cfg:
            n = int(round(sc["dur"] * self.fps))
            tl.append((f, f + n, sc))
            f += n
        return tl, f

    def render_scene_frame(self, sc, lf, n):
        return self.SCENE_FN[sc["type"]](self, sc, lf, n)

    def run(self, out_path, workdir):
        tl, total = self.build_timeline()
        os.makedirs(workdir, exist_ok=True)
        print(f"total frames: {total} @ {self.fps}fps", flush=True)
        for idx, (a, b, sc) in enumerate(tl):
            for f in range(a, b):
                lf = f - a
                img = self.render_scene_frame(sc, lf, b - a)
                if f >= b - self.xfade and idx + 1 < len(tl):
                    na, nb, nsc = tl[idx + 1]
                    t = (f - (b - self.xfade)) / self.xfade
                    nxt = self.render_scene_frame(nsc, f - na, nb - na)
                    img = Image.blend(img.convert("RGB"), nxt.convert("RGB"), self.eo(t))
                img.convert("RGB").save(f"{workdir}/f{f:04d}.png")
            print(f"scene {idx} ({sc['type']}) done", flush=True)
        subprocess.run(["ffmpeg", "-y", "-framerate", str(self.fps),
                        "-i", f"{workdir}/f%04d.png", "-c:v", "libx264", "-crf", "20",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_path],
                       check=True, capture_output=True)
        return total


def main():
    cfg_path = sys.argv[1]
    audio = None
    fast = "--fast" in sys.argv
    if "--audio" in sys.argv:
        audio = sys.argv[sys.argv.index("--audio") + 1]
    cfg = json.load(open(cfg_path))
    cfg_dir = os.path.dirname(os.path.abspath(cfg_path))
    def res(p):
        if os.path.isabs(p):
            return p
        c = os.path.join(cfg_dir, p)
        return c if os.path.exists(c) else os.path.join(HERE, p)
    cfg["photos"] = [res(p) for p in cfg.get("photos", [])]
    if "logo" in cfg and not os.path.isabs(cfg["logo"]):
        cfg["logo"] = os.path.join(cfg_dir, cfg["logo"])
    eng = Engine(cfg, fast=fast)
    out = cfg.get("out", "/downloads/out.mp4")
    if not os.path.isabs(out):
        out = os.path.join(cfg_dir, out)
    workdir = os.path.join("/tmp", "frames_" + os.path.splitext(os.path.basename(cfg_path))[0])
    eng.run(out + ".silent.mp4" if audio else out, workdir)
    if audio:
        subprocess.run(["ffmpeg", "-y", "-i", out + ".silent.mp4", "-i", audio,
                        "-c:v", "copy", "-c:a", "aac", "-shortest", out],
                       check=True, capture_output=True)
        os.remove(out + ".silent.mp4")
    print("wrote", out, flush=True)


if __name__ == "__main__":
    main()
