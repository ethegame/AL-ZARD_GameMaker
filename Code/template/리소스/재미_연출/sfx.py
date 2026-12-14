# sfx.py — 코드로 짧은 효과음을 합성하고, 사람이 듣기 전에 기계로 한 번 거른다. (sfxr 계열과 같은 생각: 파형 + 엔벨로프 + 주파수 슬라이드 + 아르페지오)
# 필요한 것: python + numpy. 작업법 = 같은 폴더 작업법.md "6. 소리" 절.
#
#   python sfx.py list                                   만들 수 있는 소리 목록
#   python sfx.py gen <소리> <출력 폴더> [--variants 4] [--steps 0] [--seed 1] [--gain 0]
#       --variants N : 같은 소리를 조금씩 다르게 N개 (반복 피로 줄이기 — Godot AudioStreamRandomizer 에 넣는다)
#       --steps N    : 콤보용으로 반음씩 올린 N개 더 (연속 획득 때 차례로 재생)
#       --gain dB    : 전체 크기 조절 (기본 0 = 최고점 -1 dBFS 에 맞춤)
#   python sfx.py all <출력 폴더>                        목록의 소리를 전부 2개씩 + listen.html
#   python sfx.py selftest <임시 폴더>                   결함을 일부러 심어 검사기가 잡는지 확인
#
# 숫자는 처음 값이다. 귀로 듣고 고친다 — AI 는 소리를 못 듣는다.
import html, json, math, sys, wave
from pathlib import Path
import numpy as np

SR = 44100

# 소리 = 레이어 목록. 레이어 = 파형·시작 주파수(Hz)·끝 주파수(Hz, 지수 슬라이드)·어택·유지·감쇠(초)·펀치·음 도약(arp)·크기
# 근거(작업법 6절): 보상 = 위로·밝게·짧게, 위험 = 아래로·탁하게, 무게 = 저음 한 겹, 어택(첫 순간)이 또렷해야 들린다.
PRESETS = {
    "good_gate": {"desc": "좋은 문 통과·코인 — 짧고 밝게, 음이 한 번 위로 도약", "layers": [
        {"wave": "square", "duty": 0.5, "f0": 880, "f1": 880, "a": 0.0, "s": 0.04, "d": 0.16, "punch": 0.5, "arp": 1.335, "arp_at": 0.05, "gain": 0.8},
        {"wave": "sine", "f0": 1760, "f1": 1760, "a": 0.0, "s": 0.0, "d": 0.08, "gain": 0.25}]},
    "multiply_gate": {"desc": "곱하기 문·파워업 — 위로 미끄러지며 떨림", "layers": [
        {"wave": "saw", "f0": 330, "f1": 1320, "a": 0.0, "s": 0.18, "d": 0.22, "vib": (12, 0.03), "gain": 0.55, "lpf": 5000},
        {"wave": "square", "duty": 0.25, "f0": 660, "f1": 2640, "a": 0.02, "s": 0.12, "d": 0.18, "gain": 0.25}]},
    "bad_gate": {"desc": "나쁜 문·손실 — 아래로 떨어지고 탁하게", "layers": [
        {"wave": "square", "duty": 0.35, "f0": 520, "f1": 130, "a": 0.0, "s": 0.06, "d": 0.24, "gain": 0.6, "lpf": 3000},
        {"wave": "noise", "f0": 0, "f1": 0, "a": 0.0, "s": 0.0, "d": 0.12, "gain": 0.25, "lpf": 2500}]},
    "hit": {"desc": "피격 — 노이즈 탁 + 아래로", "layers": [
        {"wave": "noise", "f0": 0, "f1": 0, "a": 0.0, "s": 0.02, "d": 0.12, "punch": 0.6, "gain": 0.6, "lpf": 6000},
        {"wave": "square", "duty": 0.5, "f0": 300, "f1": 90, "a": 0.0, "s": 0.02, "d": 0.14, "gain": 0.45}]},
    "explosion": {"desc": "폭발·무리 전멸 — 노이즈 + 저음 한 겹(무게)", "layers": [
        {"wave": "noise", "f0": 0, "f1": 0, "a": 0.0, "s": 0.12, "d": 0.6, "punch": 0.7, "gain": 0.9, "lpf": 900},
        {"wave": "sine", "f0": 110, "f1": 40, "a": 0.0, "s": 0.08, "d": 0.5, "gain": 0.7}]},
    "jump": {"desc": "점프 — 위로 짧게", "layers": [
        {"wave": "square", "duty": 0.3, "f0": 300, "f1": 700, "a": 0.0, "s": 0.08, "d": 0.12, "gain": 0.6}]},
    "blip": {"desc": "UI 선택 — 아주 짧게 (BGM 조성 음에 맞추면 덜 거슬림)", "layers": [
        {"wave": "square", "duty": 0.5, "f0": 1046.5, "f1": 1046.5, "a": 0.0, "s": 0.03, "d": 0.05, "gain": 0.5, "hpf": 300}]},
    "warning": {"desc": "위험 예고 — 날카로운 앞머리, 두 번 반복", "layers": [
        {"wave": "saw", "f0": 740, "f1": 700, "a": 0.0, "s": 0.07, "d": 0.03, "gain": 0.5, "repeat": 0.14, "lpf": 6000}]},
    "win": {"desc": "승리 징글 — 장3화음 위로 세 번 도약", "layers": [
        {"wave": "square", "duty": 0.5, "f0": 523.25, "f1": 523.25, "a": 0.0, "s": 0.45, "d": 0.35, "arp_seq": [1.0, 1.26, 1.498, 2.0], "arp_step": 0.11, "gain": 0.6},
        {"wave": "sine", "f0": 261.6, "f1": 261.6, "a": 0.01, "s": 0.5, "d": 0.4, "gain": 0.35}]},
}


def _osc(kind, freq, duty, rng, n):
    phase = np.cumsum(freq / SR) % 1.0
    if kind == "sine":
        return np.sin(2 * np.pi * phase)
    if kind == "square":
        return np.where(phase < duty, 1.0, -1.0)
    if kind == "saw":
        return 2.0 * phase - 1.0
    if kind == "triangle":
        return 1.0 - 4.0 * np.abs(phase - 0.5)
    # noise: 주파수 대신 샘플·홀드 없이 흰 노이즈
    return rng.uniform(-1.0, 1.0, n)


def _onepole_lp(x, cutoff):
    a = math.exp(-2 * math.pi * cutoff / SR)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc = (1 - a) * x[i] + a * acc
        y[i] = acc
    return y


def _layer(L, rng, pitch_mul):
    a, s, d = L.get("a", 0.0), L.get("s", 0.0), L.get("d", 0.1)
    total = a + s + d
    rep = L.get("repeat")
    seg_len = total
    if rep:
        total = rep + seg_len
    n = max(int(total * SR), 1)
    t = np.arange(n) / SR
    tt = (t % rep) if rep else t
    # 엔벨로프: 어택 선형 ↑, 유지(펀치 = 유지 시작에 살짝 더 크게), 감쇠 선형 ↓
    env = np.zeros(n)
    if a > 0:
        m = tt < a
        env[m] = tt[m] / a
    m = (tt >= a) & (tt < a + s)
    punch = L.get("punch", 0.0)
    if s > 0:
        env[m] = 1.0 + punch * (1.0 - (tt[m] - a) / s)
    m = (tt >= a + s) & (tt < seg_len)
    env[m] = (1.0 - (tt[m] - a - s) / d) * (1.0 if s > 0 else 1.0 + punch)
    if rep:
        env[t >= rep + seg_len] = 0.0
    # 주파수: 지수 슬라이드(귀에 고르게 들림) + 음 도약 + 떨림
    f0, f1 = L["f0"] * pitch_mul, L["f1"] * pitch_mul
    if f0 > 0:
        r = np.clip(tt / max(seg_len, 1e-6), 0, 1)
        freq = f0 * (f1 / f0) ** r
        if "arp" in L:
            freq = np.where(tt >= L.get("arp_at", 0.05), freq * L["arp"], freq)
        if "arp_seq" in L:
            idx = np.minimum((tt / L["arp_step"]).astype(int), len(L["arp_seq"]) - 1)
            freq = freq * np.array(L["arp_seq"])[idx]
        if "vib" in L:
            rate, depth = L["vib"]
            freq = freq * (1.0 + depth * np.sin(2 * np.pi * rate * t))
    else:
        freq = np.zeros(n)
    x = _osc(L["wave"], freq, L.get("duty", 0.5), rng, n) * env * L.get("gain", 1.0)
    if "lpf" in L:
        x = _onepole_lp(_onepole_lp(x, L["lpf"]), L["lpf"])   # 두 번 = 더 가파르게 (한 번이면 노이즈가 여전히 밝다 — 실측 폭발 6~7 kHz)
    if "hpf" in L:
        x = x - _onepole_lp(x, L["hpf"])
    return x


def render(name, rng, pitch_mul=1.0, jitter=0.0):
    p = PRESETS[name]
    # 변형: 음높이 ±jitter 반음, 길이·크기 조금씩 (같은 소리인데 기계 반복처럼 안 들리게)
    mul = pitch_mul * (2 ** (rng.uniform(-jitter, jitter) / 12)) if jitter else pitch_mul
    parts = []
    for L in p["layers"]:
        L2 = dict(L)
        if jitter:
            L2["d"] = L["d"] * rng.uniform(0.9, 1.1)
            L2["gain"] = L.get("gain", 1.0) * rng.uniform(0.9, 1.0)
        parts.append(_layer(L2, rng, mul))
    n = max(len(x) for x in parts)
    out = np.zeros(n)
    for x in parts:
        out[:len(x)] += x
    out -= out.mean()                                   # 직류 빼기
    fade = min(int(0.004 * SR), n)                       # 끝 4ms 페이드 — 딸깍 방지
    out[-fade:] *= np.linspace(1, 0, fade)
    return out


def normalize(x, gain_db=0.0):
    peak = np.max(np.abs(x)) or 1.0
    return x / peak * (10 ** ((-1.0 + gain_db) / 20))    # 최고점 -1 dBFS


def write_wav(path, x):
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def check(x):
    """사람 귀 전에 거르는 것 — 문제 목록(빈 목록 = 통과)."""
    problems = []
    peak = float(np.max(np.abs(x)))
    if peak >= 0.999:
        problems.append("클리핑 — 최고점이 0 dBFS 에 닿음")
    if peak < 0.05:
        problems.append("너무 작음 — 최고점 -26 dBFS 아래")
    if abs(float(np.mean(x))) > 0.01:
        problems.append("직류 치우침 — 스피커가 딸깍거릴 수 있음")
    head = np.argmax(np.abs(x) > 0.05 * peak) / SR if peak > 0 else 0
    if head > 0.02:
        problems.append(f"앞머리 무음 {head*1000:.0f}ms — 반응이 늦게 들림 (20ms 넘음)")
    if abs(x[-1]) > 0.02:
        problems.append("끝이 뚝 끊김 — 딸깍 소리")
    dur = len(x) / SR
    if dur > 2.0:
        problems.append(f"길이 {dur:.2f}초 — 효과음으론 김, 다음 소리를 덮음")
    return problems


def gen(name, outdir, variants=4, steps=0, seed=1, gain=0.0):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    made = []
    for i in range(variants):
        x = normalize(render(name, rng, jitter=0.6 if variants > 1 else 0.0), gain)
        path = outdir / f"sfx_{name}_{i + 1}.wav"
        write_wav(path, x)
        made.append({"file": path.name, "problems": check(x), "seconds": round(len(x) / SR, 3)})
    # 콤보: 반음(×1.0595)씩 올린 단계 — 연속 획득 때 차례로 재생해 '이어진다'를 들려 줌
    for k in range(1, steps + 1):
        x = normalize(render(name, np.random.default_rng(seed), pitch_mul=2 ** (k / 12)), gain)
        path = outdir / f"sfx_{name}_combo{k:02d}.wav"
        write_wav(path, x)
        made.append({"file": path.name, "problems": check(x), "seconds": round(len(x) / SR, 3)})
    return made


def listen_page(outdir, rows):
    items = "".join(
        f"<tr><td>{html.escape(r['file'])}</td><td><audio controls src='{html.escape(r['file'])}'></audio></td>"
        f"<td>{'통과' if not r['problems'] else html.escape(' / '.join(r['problems']))}</td></tr>" for r in rows)
    Path(outdir, "listen.html").write_text(
        "<!doctype html><meta charset='utf-8'><title>효과음 듣기</title><table border=1 cellpadding=4>"
        "<tr><th>파일</th><th>듣기</th><th>기계 검사</th></tr>" + items + "</table>", encoding="utf-8")


def selftest(outdir):
    ok = True
    x = normalize(render("hit", np.random.default_rng(1)))
    if check(x):
        print("기본 소리가 검사에 걸림:", check(x)); ok = False
    bad = {"클리핑": x * 1.5, "앞머리 무음": np.concatenate([np.zeros(int(0.05 * SR)), x]),
           "끊김": np.concatenate([x, [0.5]]), "직류": x + 0.2}
    for label, y in bad.items():
        if not check(np.clip(y, -1, 1) if label == "클리핑" else y):
            print("못 잡음:", label); ok = False
    print("자체 시험 통과" if ok else "자체 시험 실패 — 검사기를 믿지 말 것")
    return ok


def main(argv):
    if len(argv) < 2 or argv[1] == "list":
        for k, v in PRESETS.items():
            print(f"{k:14s} {v['desc']}")
        return 0
    cmd = argv[1]
    opts = {}
    rest = []
    i = 2
    while i < len(argv):
        if argv[i].startswith("--"):
            opts[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            rest.append(argv[i])
            i += 1
    if cmd == "gen":
        name, outdir = rest[0], rest[1]
        if name not in PRESETS:
            print("모르는 소리:", name, "— python sfx.py list"); return 1
        rows = gen(name, outdir, int(opts.get("variants", 4)), int(opts.get("steps", 0)), int(opts.get("seed", 1)), float(opts.get("gain", 0)))
        listen_page(outdir, rows)
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0 if all(not r["problems"] for r in rows) else 2
    if cmd == "all":
        outdir = rest[0]
        rows = []
        for name in PRESETS:
            rows += gen(name, outdir, 2, 0, 1, 0.0)
        listen_page(outdir, rows)
        bad = [r for r in rows if r["problems"]]
        print(f"{len(rows)}개 만듦, 검사 걸림 {len(bad)}개 — {Path(outdir, 'listen.html')}")
        for r in bad:
            print(" ", r["file"], r["problems"])
        return 0 if not bad else 2
    if cmd == "selftest":
        return 0 if selftest(rest[0] if rest else ".") else 1
    print(__doc__ or "python sfx.py list")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
