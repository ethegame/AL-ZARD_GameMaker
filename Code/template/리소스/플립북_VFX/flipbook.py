# -*- coding: utf-8 -*-
"""플립북 VFX 도구 — AL-ZARD_GameMaker 앱 지식 (작업법 = 같은 폴더 작업법.md).

두 가지 일:
  gen   그림 도구 없이 코드로 물 이펙트 플립북을 뽑는다 (slash 물 칼 궤적 · ring 퍼지는 물결+물방울 · burst 솟는 물보라)
  pack  다른 도구(Blender 등)로 렌더한 연번 PNG 를 칸칸이 한 장으로 묶는다

필요: Python 3 + Pillow + NumPy (ComfyUI 의 python_embeded 에 들어 있음).
결과: 시트 PNG(투명 배경) + 같은 이름 .json (cols·rows·frames·cell·pad·fps) + --preview 면 확인용 GIF.

예:
  python flipbook.py gen slash out/vfx_water_slash.png --frames 16 --cell 128 --preview out/slash.gif
  python flipbook.py pack renders/ out/vfx_splash.png --frames 25 --cell 128 --trim --preview out/splash.gif
"""
import argparse
import glob
import json
import math
import os
import re
import sys

try:
    import numpy as np
    from PIL import Image
except ImportError:
    sys.exit("Pillow 와 NumPy 가 필요합니다: pip install pillow numpy (ComfyUI 가 있으면 그 python_embeded 로 실행)")


# ---------------------------------------------------------------- 노이즈
class Noise:
    """격자 값 노이즈 + 겹치기(fbm). 아무 좌표 배열에서나 뽑을 수 있어 흐르는 노이즈를 만들기 쉽다."""

    def __init__(self, seed, size=256):
        self.n = size
        self.table = np.random.default_rng(seed).random((size, size)).astype(np.float32)

    def value(self, x, y):
        xi = np.floor(x).astype(np.int64)
        yi = np.floor(y).astype(np.int64)
        fx = x - xi
        fy = y - yi
        u = fx * fx * (3 - 2 * fx)
        v = fy * fy * (3 - 2 * fy)
        n = self.n
        x0, x1 = xi % n, (xi + 1) % n
        y0, y1 = yi % n, (yi + 1) % n
        t = self.table
        a = t[y0, x0] + (t[y0, x1] - t[y0, x0]) * u
        b = t[y1, x0] + (t[y1, x1] - t[y1, x0]) * u
        return a + (b - a) * v

    def fbm(self, x, y, octaves=4):
        total = np.zeros_like(x, dtype=np.float32)
        amp, freq, norm = 1.0, 1.0, 0.0
        for i in range(octaves):
            total += amp * self.value(x * freq + i * 17.3, y * freq + i * 31.7)
            norm += amp
            amp *= 0.5
            freq *= 2.0
        return total / norm


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_in(t):
    return t ** 2


def hex_rgb(s):
    s = s.lstrip("#")
    if len(s) != 6:
        raise argparse.ArgumentTypeError("색은 6자리 16진수 (예: 5aa8ff)")
    return tuple(int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


# ---------------------------------------------------------------- 코드로 뽑는 이펙트
# 각 함수: (칸 좌표 x,y ∈ [-1,1], y 아래로 +) 와 시간 t ∈ [0,1] → (흰 정도 core 0~1, 알파 0~1)

def fx_slash(x, y, t, nz):
    """초승달 물 칼 궤적: 머리가 호를 따라 앞으로 가고 꼬리가 따라오며, 노이즈로 깎여 사라진다."""
    r = np.sqrt(x * x + y * y)
    a0, a1 = -2.6, 0.6                      # 호의 시작·끝 각도(라디안) — 왼쪽 위에서 오른쪽 아래로 휘두름
    s = (np.arctan2(y, x) - a0) / (a1 - a0)  # 호를 따라 0→1
    head = ease_out(min(1.0, t / 0.45))
    tail = ease_in(max(0.0, (t - 0.12) / 0.88)) * 1.02
    span = max(head - tail, 1e-4)
    along = np.clip((s - tail) / span, 0.0, 1.0)     # 꼬리 0 → 머리 1
    inside = (s >= tail) & (s <= head)
    rc = 0.62
    width = 0.04 + 0.22 * np.sin(np.pi * np.clip(along * 0.85 + 0.1, 0, 1)) ** 0.7
    wobble = (nz.fbm(r * 5.0 + 9.0, s * 9.0 - t * 6.0) - 0.5) * 0.16   # 가장자리 출렁임
    d = np.abs(r - rc + wobble) / width
    tip = smoothstep(0.0, 0.10, head - s) * smoothstep(0.0, 0.06, s - tail)  # 머리·꼬리 끝을 가늘게
    band = (1 - smoothstep(0.35, 1.0, d)) * inside * tip
    flow = nz.fbm(r * 7.0, s * 12.0 - t * 9.0)       # 호를 따라 흐르는 물결
    thr = 0.32 + 0.6 * t ** 1.4                      # 처음부터 가장자리가 찢기고, 갈수록 더 깎임
    alpha = smoothstep(thr, thr + 0.12, band * (0.45 + flow * (0.6 + 0.4 * along)))
    # 바깥쪽으로 흩어지는 물방울 (호 바깥 띠에서만)
    spray_zone = smoothstep(0.9, 1.3, d) * (1 - smoothstep(1.6, 2.6, d)) * inside * (r > rc) * (1 - t * 0.7)
    spray = smoothstep(0.80, 0.86, nz.fbm(x * 26.0 + t * 3.0, y * 26.0, 2)) * spray_zone
    alpha = np.maximum(alpha, spray)
    streak = smoothstep(0.58, 0.78, nz.fbm(r * 34.0, s * 2.5 + 40.0, 3))  # 결 따라 흰 줄
    foam = smoothstep(0.5, 0.72, nz.fbm(r * 16.0 + 3.0, s * 22.0 - t * 14.0))  # 호를 따라 흘러가는 포말
    rim = smoothstep(0.45, 0.85, d) * (d < 1.0)                              # 물 막 가장자리는 밝다
    white = np.maximum(np.maximum(streak, foam), rim * 0.8)
    alpha = np.maximum(alpha * (0.45 + 0.55 * white), spray)                # 몸통은 반투명, 흰 결만 진하게
    core = np.clip(white + spray * 0.8, 0, 1)
    return core, alpha


def fx_ring(x, y, t, nz, drops=42):
    """바닥에 퍼지는 물결 고리 + 바깥으로 튀는 물방울."""
    r = np.sqrt(x * x + y * y)
    R = 0.12 + 0.76 * ease_out(t)
    width = 0.13 * (1 - t) + 0.025
    d = np.abs(r - R) / width
    band = 1 - smoothstep(0.45, 1.0, d)
    n = nz.fbm(x * 5.0 + 3.0, y * 5.0 - t * 2.5)
    thr = 0.18 + 0.62 * t
    alpha = smoothstep(thr, thr + 0.2, n) * band
    core = (1 - d).clip(0, 1) ** 2
    rng = np.random.default_rng(int(nz.table[7, 7] * 1e6))
    for _ in range(drops):
        th = rng.uniform(0, 2 * np.pi)
        sp = rng.uniform(0.55, 1.15)
        size = rng.uniform(0.02, 0.05) * (1 - t * 0.85)
        p = sp * ease_out(t) * 0.92
        dx, dy = x - np.cos(th) * p, y - np.sin(th) * p
        dot = 1 - smoothstep(size * 0.4, size, np.sqrt(dx * dx + dy * dy))
        alpha = np.maximum(alpha, dot * (1 - t) ** 0.6)
        core = np.maximum(core, dot * 0.8)
    return core, alpha


def fx_burst(x, y, t, nz):
    """위에서 본 솟는 물보라: 가장자리가 들쭉날쭉한 원이 커지며 가운데부터 비어 간다."""
    r = np.sqrt(x * x + y * y)
    th = np.arctan2(y, x)
    R = 0.18 + 0.74 * ease_out(t)
    edge = nz.fbm(np.cos(th) * 2.2 + 5.0, np.sin(th) * 2.2 + 5.0)   # 원 둘레를 따라 이어지는 노이즈
    L = R * (0.4 + 0.75 * edge)
    mask = 1 - smoothstep(L - 0.06, L, r)
    rin = 0.85 * R * max(0.0, (t - 0.25) / 0.75)
    hollow = smoothstep(rin - 0.08, rin, r) if rin > 0 else 1.0
    n = nz.fbm(x * 6.0 - 7.0, y * 6.0 + t * 3.0)
    thr = 0.1 + 0.6 * t ** 1.3
    alpha = smoothstep(thr, thr + 0.18, n) * mask * hollow
    foam = smoothstep(0.42, 0.68, nz.fbm(x * 14.0 + 2.0, y * 14.0 - t * 4.0))   # 흰 포말 결
    rim = smoothstep(L * 0.55, L * 0.95, r)                                    # 바깥 테두리가 더 희다
    core = np.clip(0.2 + foam * 0.6 + rim * 0.4, 0, 1)
    return core, alpha


EFFECTS = {"slash": fx_slash, "ring": fx_ring, "burst": fx_burst}


def gen_frames(kind, frames, cell, seed, edge_color, core_color):
    nz = Noise(seed)
    lin = (np.arange(cell, dtype=np.float32) + 0.5) / cell * 2 - 1
    x, y = np.meshgrid(lin, lin)
    edge = np.array(edge_color, dtype=np.float32)
    corec = np.array(core_color, dtype=np.float32)
    out = []
    for i in range(frames):
        t = i / max(frames - 1, 1)
        core, alpha = EFFECTS[kind](x, y, t, nz)
        core = np.broadcast_to(core, x.shape)[..., None]
        rgb = edge + (corec - edge) * core
        a = np.clip(alpha, 0, 1)[..., None]
        img = np.concatenate([rgb, a], axis=-1)
        out.append(Image.fromarray((img * 255 + 0.5).astype(np.uint8), "RGBA"))
    return out


# ---------------------------------------------------------------- 묶기
def natural_key(path):
    """f2 가 f10 앞에 오게 — 숫자 부분은 숫자로 비교 (0 채움 없는 렌더 이름 대비)."""
    name = os.path.basename(path).lower()
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)]


def has_alpha(im):
    return im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)


def load_frames(src, luma_alpha, black=0, n=0):
    paths = sorted(glob.glob(os.path.join(src, "*.png")), key=natural_key)
    if not paths:
        sys.exit(f"PNG 가 없습니다: {src}")
    paths = pick(paths, n)                      # 고를 칸만 연다 — 큰 렌더 수백 장을 다 올리지 않게
    frames = []
    for p in paths:
        im = Image.open(p)
        if luma_alpha or not has_alpha(im):
            g = im.convert("L")
            if black > 0:                       # 어두운 바닥·잡티를 투명으로: black 이하 = 0, 그 위는 다시 0~255 로 늘림
                g = g.point(lambda v: 0 if v <= black else min(255, round((v - black) * 255 / (255 - black))))
            im = im.convert("RGB")
            im.putalpha(g)                      # 검은 배경 렌더: 밝기 = 알파
        frames.append(im.convert("RGBA"))
    return frames


def pick(frames, n):
    if not n or n >= len(frames):
        return frames
    idx = [round(i * (len(frames) - 1) / (n - 1)) for i in range(n)] if n > 1 else [0]
    return [frames[i] for i in idx]


def trim_union(frames):
    box = None
    for f in frames:
        b = f.getchannel("A").point(lambda v: 255 if v > 4 else 0).getbbox()
        if b:
            box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    if box is None:
        return frames
    return [f.crop(box) for f in frames]       # 모든 칸이 같은 상자 → 칸끼리 위치가 어긋나지 않음


def fit(im, cell):
    w, h = im.size
    k = cell / max(w, h)
    im = im.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    canvas = Image.new("RGBA", (cell, cell), (0, 0, 0, 0))
    canvas.paste(im, ((cell - im.width) // 2, (cell - im.height) // 2))
    return canvas


def make_sheet(frames, cell, pad, cols):
    n = len(frames)
    cols = cols or math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    step = cell + pad * 2
    sheet = Image.new("RGBA", (cols * step, rows * step), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        if f.size != (cell, cell):
            f = fit(f, cell)
        sheet.paste(f, ((i % cols) * step + pad, (i // cols) * step + pad))
    return sheet, cols, rows


def save(sheet, frames, out, cols, rows, cell, pad, fps, preview, extra):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    sheet.save(out)
    meta = {"cols": cols, "rows": rows, "frames": len(frames), "cell": cell, "pad": pad,
            "fps": fps, "size": [sheet.width, sheet.height]}
    meta.update(extra)
    with open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    if preview:
        bg = (32, 34, 38, 255)
        gif = []
        for f in frames:
            if f.size != (cell, cell):
                f = fit(f, cell)
            base = Image.new("RGBA", f.size, bg)
            gif.append(Image.alpha_composite(base, f).convert("P", palette=Image.ADAPTIVE))
        gif[0].save(preview, save_all=True, append_images=gif[1:], duration=int(1000 / fps), loop=0, disposal=2)
    print(json.dumps({"sheet": os.path.abspath(out), **meta, "preview": os.path.abspath(preview) if preview else ""},
                     ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description="플립북 VFX 도구 (작업법.md 참고)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gen", help="코드로 물 이펙트 플립북 뽑기")
    g.add_argument("kind", choices=sorted(EFFECTS))
    g.add_argument("out")
    g.add_argument("--frames", type=int, default=16)
    g.add_argument("--cell", type=int, default=128)
    g.add_argument("--pad", type=int, default=1, help="칸 둘레 빈 픽셀 (필터 번짐 막기)")
    g.add_argument("--seed", type=int, default=7)
    g.add_argument("--edge", type=hex_rgb, default=hex_rgb("4f9dff"), help="가장자리 색 (16진수)")
    g.add_argument("--core", type=hex_rgb, default=hex_rgb("f4fbff"), help="가운데 색 (16진수)")
    g.add_argument("--fps", type=int, default=24)
    g.add_argument("--preview", default="", help="확인용 GIF 경로")

    p = sub.add_parser("pack", help="연번 PNG 를 칸칸이 한 장으로")
    p.add_argument("src", help="PNG 가 든 폴더 (이름순)")
    p.add_argument("out")
    p.add_argument("--frames", type=int, default=0, help="고르게 뽑을 칸 수 (0 = 전부)")
    p.add_argument("--cell", type=int, default=128)
    p.add_argument("--pad", type=int, default=1)
    p.add_argument("--cols", type=int, default=0, help="가로 칸 수 (0 = 정사각에 가깝게)")
    p.add_argument("--trim", action="store_true", help="모든 칸 공통 상자로 빈 곳 자르기")
    p.add_argument("--luma-alpha", action="store_true", help="검은 배경 렌더: 밝기를 알파로")
    p.add_argument("--black", type=int, default=0, help="--luma-alpha 와 함께: 이 밝기(0~254) 이하는 투명 — 배경이 완전한 검정이 아닐 때")
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--preview", default="")

    a = ap.parse_args()
    if a.cmd == "gen":
        if not 1 <= a.frames <= 256 or not 16 <= a.cell <= 1024:
            sys.exit("--frames 1~256, --cell 16~1024")
        frames = gen_frames(a.kind, a.frames, a.cell, a.seed, a.edge, a.core)
        sheet, cols, rows = make_sheet(frames, a.cell, a.pad, 0)
        save(sheet, frames, a.out, cols, rows, a.cell, a.pad, a.fps, a.preview, {"kind": a.kind, "seed": a.seed})
    else:
        if not 0 <= a.black <= 254:
            sys.exit("--black 0~254")
        frames = load_frames(a.src, a.luma_alpha, a.black, a.frames)
        if a.trim:
            frames = trim_union(frames)
        frames = [fit(f, a.cell) for f in frames]
        sheet, cols, rows = make_sheet(frames, a.cell, a.pad, a.cols)
        save(sheet, frames, a.out, cols, rows, a.cell, a.pad, a.fps, a.preview, {"source": os.path.abspath(a.src)})


if __name__ == "__main__":
    main()
