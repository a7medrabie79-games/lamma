import sys, os, json, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render as R
from PIL import Image

def load(cfg_path):
    cfg = json.load(open(cfg_path))
    d = os.path.dirname(os.path.abspath(cfg_path))
    def res(p):
        if os.path.isabs(p): return p
        c = os.path.join(d, p)
        return c if os.path.exists(c) else os.path.join(HERE, p)
    cfg['photos'] = [res(p) for p in cfg.get('photos', [])]
    if 'logo' in cfg and not os.path.isabs(cfg['logo']):
        cfg['logo'] = res(cfg['logo'])
    return cfg

mode = sys.argv[1]
cfg = load(sys.argv[2])
work = sys.argv[3]
eng = R.Engine(cfg)
tl, total = eng.build_timeline()
if mode == 'total':
    print(total, round(total / eng.fps, 2))
elif mode == 'frames':
    os.makedirs(work, exist_ok=True)
    a, b = int(sys.argv[4]), int(sys.argv[5])
    for f in range(a, min(b, total)):
        for idx, (sa, sb, sc) in enumerate(tl):
            if sa <= f < sb:
                img = eng.render_scene_frame(sc, f - sa, sb - sa)
                if f >= sb - eng.xfade and idx + 1 < len(tl):
                    na, nb, nsc = tl[idx + 1]
                    t = (f - (sb - eng.xfade)) / eng.xfade
                    nxt = eng.render_scene_frame(nsc, f - na, nb - na)
                    img = Image.blend(img.convert('RGB'), nxt.convert('RGB'), eng.eo(t))
                img.convert('RGB').save(f'{work}/f{f:04d}.png', compress_level=1)
                break
    print('rendered', a, '->', min(b, total), 'of', total)
elif mode == 'encode':
    out = sys.argv[4]
    subprocess.run(['ffmpeg', '-y', '-framerate', str(eng.fps), '-i', f'{work}/f%04d.png',
                    '-c:v', 'libx264', '-crf', '20', '-pix_fmt', 'yuv420p',
                    '-movflags', '+faststart', out], check=True, capture_output=True)
    print('encoded', out)
