# 코드 BGM — 음표를 글로 적어 반복 BGM 을 만들고, 사람이 듣기 전에 기계로 한 번 거른다.
# 필요한 것: python + numpy (ffmpeg 가 있으면 OGG 도 만든다). 작업법 = 같은 폴더 작업법.md
#
#   python bgm.py render <후보.json> <출력 폴더>   후보마다 WAV·OGG·MIDI + 검사 + listen.html
#   python bgm.py selftest <출력 폴더>             결함 4종을 일부러 심어 검사기가 잡는지 확인
import html, json, math, shutil, struct, subprocess, sys, wave
from pathlib import Path
import numpy as np

SR = 44100
PC = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
NAMES = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
QUAL = {'': [0, 4, 7], 'm': [0, 3, 7], '7': [0, 4, 7, 10], 'm7': [0, 3, 7, 10], 'maj7': [0, 4, 7, 11],
        'dim': [0, 3, 6], 'sus4': [0, 5, 7], 'sus2': [0, 2, 7]}
TIMBRES = ['recorder', 'ocarina', 'marimba', 'chip', 'pluck', 'pad', 'bell', 'bass']


# ---------------- 악보 ----------------
def pitch(tok):
    if tok == 'r':
        return None
    i, acc = 1, 0
    while i < len(tok) and tok[i] in '#b':
        acc += 1 if tok[i] == '#' else -1
        i += 1
    return 12 * (int(tok[i:]) + 1) + PC[tok[0].upper()] + acc


def name_of(m):
    return f"{NAMES[m % 12]}{m // 12 - 1}"


def parse_voice(text, bar_beats=4):
    """마디 = '|', 토큰 = 음[:박] (예 E5:0.5, 쉼표 r). '=0.5' 는 그 마디의 기본 박. 마디마다 박 합을 검사."""
    notes, t = [], 0.0
    bars = [b.strip() for b in text.strip().split('|') if b.strip()]
    for bi, b in enumerate(bars):
        d, s = 1.0, 0.0
        for tok in b.split():
            if tok.startswith('='):
                d = float(tok[1:])
                continue
            p, dur = (tok.split(':')[0], float(tok.split(':')[1])) if ':' in tok else (tok, d)
            m = pitch(p)
            if m is not None:
                notes.append([t + s, dur, m])
            s += dur
        if abs(s - bar_beats) > 1e-9:
            raise ValueError(f'{bi + 1}마디: 박 합 {s:g} ≠ {bar_beats}  ({b})')
        t += bar_beats
    return notes, len(bars)


def chord_pcs(name):
    root, rest = PC[name[0]], name[1:]
    if rest[:1] in ('#', 'b'):
        root += 1 if rest[0] == '#' else -1
        rest = rest[1:]
    if rest not in QUAL:
        raise ValueError(f'모르는 코드 {name} (쓸 수 있는 꼴: {", ".join("X" + q for q in QUAL)})')
    root %= 12
    return root, [(root + i) % 12 for i in QUAL[rest]]


def build(s):
    chords = s['chords']
    voices = []  # (이름, 음색, 크기, 음표들)
    mel, nb = parse_voice(s['melody'])
    if nb != len(chords):
        raise ValueError(f'선율 {nb}마디 ≠ 코드 {len(chords)}마디')
    voices.append(('melody', s.get('timbre', 'recorder'), 0.5, mel))
    for i, ex in enumerate(s.get('extra', [])):  # 겹 선율(2스테이지 이상)
        n, nb = parse_voice(ex['notes'])
        if nb != len(chords):
            raise ValueError(f'extra[{i}] {nb}마디 ≠ 코드 {len(chords)}마디')
        voices.append((f'extra{i + 1}', ex.get('timbre', 'marimba'), ex.get('gain', 0.3), n))
    bass, chd, drums = [], [], []
    if s.get('bass', 'auto') == 'auto':
        for bi, c in enumerate(chords):
            root, _ = chord_pcs(c)
            base = 36 + root + (12 if 36 + root < 40 else 0)
            for beat, m in enumerate([base, base + 7, base, base + 7]):
                m = s.get('bass_patch', {}).get(f'{bi + 1}:{beat}', m)
                bass.append([bi * 4 + beat, 1.0, m])
    elif s.get('bass') != 'none':
        bass, _ = parse_voice(s['bass'])
    if bass:
        voices.append(('bass', 'bass', 0.4, bass))
    if s.get('pad', True):
        for bi, c in enumerate(chords):
            for pc in chord_pcs(c)[1][:3]:
                m = 48 + pc
                while m < 55:
                    m += 12
                chd.append([bi * 4, 4.0, m])
        voices.append(('chords', 'pad', 0.12, chd))
    pat = s.get('drums', 'basic')
    for bi in range(len(chords)):
        b0 = bi * 4
        if pat == 'basic':  # 정박만
            for k in range(4):
                drums += [[b0 + k, 'hat'], [b0 + k, 'kick' if k % 2 == 0 else 'snare']]
        elif pat == 'bouncy':  # 통통 튀는 엇박
            drums += [[b0 + k / 2, 'hat'] for k in range(8)]
            drums += [[b0, 'kick'], [b0 + 1.5, 'kick'], [b0 + 2.5, 'kick'], [b0 + 1, 'snare'], [b0 + 3, 'snare']]
    return {'voices': voices, 'drums': drums, 'bars': len(chords)}


# ---------------- 합성 ----------------
def gate_env(gate_s, a, rel):
    ng, nr = max(1, int(gate_s * SR)), int(rel * SR)
    e = np.ones(ng + nr)
    na = min(ng, int(a * SR))
    if na:
        e[:na] = np.linspace(0, 1, na, endpoint=False)
    if nr:
        e[ng:] = np.linspace(1, 0, nr)
    return e


def vib_phase(f, n, depth=0.003):
    t = np.arange(n) / SR
    fi = f * (1 + depth * np.clip((t - 0.15) / 0.25, 0, 1) * np.sin(2 * np.pi * 5.2 * t))
    return 2 * np.pi * np.cumsum(fi) / SR


def additive(phase, f, amps, cos=False):
    out = np.zeros_like(phase)
    for k, a in enumerate(amps, 1):
        if a and k * f < SR * 0.45:  # 나이퀴스트 넘는 배음은 버림 (거친 잡음 방지)
            out += a * (np.cos(k * phase) if cos else np.sin(k * phase))
    return out


def band_noise(n, lo, hi, rng):
    X = np.fft.rfft(rng.standard_normal(n))
    fr = np.fft.rfftfreq(n, 1 / SR)
    X[(fr < lo) | (fr > hi)] = 0
    y = np.fft.irfft(X, n)
    return y / (np.sqrt(np.mean(y ** 2)) + 1e-12)


def tone(timbre, f, gate_s, rng, breath=0.0):
    if timbre == 'recorder':
        e = gate_env(gate_s, 0.025, 0.06)
        return additive(vib_phase(f, len(e)), f, [1, .22, .10, .04]) * e
    if timbre == 'ocarina':
        e = gate_env(gate_s, 0.04, 0.08)
        y = additive(vib_phase(f, len(e), 0.004), f, [1, .04, .02]) * e
        if breath:  # 숨소리 (selftest 결함용 — 평소엔 0)
            y += breath * band_noise(len(e), 1500, 9000, rng) * e
        return y
    if timbre in ('marimba', 'bell'):
        n = int(min(gate_s + 0.5, 1.2 if timbre == 'marimba' else 2.0) * SR)
        t = np.arange(n) / SR
        ph = 2 * np.pi * f * t
        if timbre == 'marimba':
            y = np.sin(ph) * np.exp(-t / 0.35) + 0.25 * np.sin(4 * ph) * np.exp(-t / 0.06)
        else:  # 종: FM
            y = np.sin(ph + 2.0 * np.exp(-t / 0.4) * np.sin(3.5 * ph)) * np.exp(-t / 0.7)
        y[:88] *= np.linspace(0, 1, 88)
        return y
    if timbre == 'chip':
        e = gate_env(gate_s, 0.004, 0.03)
        amps = [math.sin(math.pi * k * 0.25) / k for k in range(1, 41)]
        return 0.7 * additive(2 * np.pi * f * np.arange(len(e)) / SR, f, amps, cos=True) * e
    if timbre == 'pluck':  # Karplus-Strong
        n = int((gate_s + 0.3) * SR)
        N = max(2, int(SR / f))
        y = np.zeros(n + N + 1)
        y[:N + 1] = rng.uniform(-1, 1, N + 1)
        y[1:N + 1] = 0.5 * (y[1:N + 1] + y[:N])
        s = N + 1
        while s < len(y):
            idx = np.arange(s, min(s + N, len(y)))
            y[idx] = 0.996 * 0.5 * (y[idx - N] + y[idx - N - 1])
            s += N
        return y[N + 1:N + 1 + n] * gate_env(gate_s, 0.002, 0.3)[:n]
    if timbre == 'pad':
        e = gate_env(gate_s, 0.15, 0.35)
        t = np.arange(len(e)) / SR
        amps = [1 / k ** 1.6 for k in range(1, 17)]
        return sum(additive(2 * np.pi * f * d * t, f * d, amps) for d in (0.996, 1.0, 1.004)) / 3 * e
    if timbre == 'bass':
        e = gate_env(gate_s * 0.85, 0.005, 0.05)
        amps = [((-1) ** ((k - 1) // 2)) / k ** 2 if k % 2 else 0 for k in range(1, 16)]
        return additive(2 * np.pi * f * np.arange(len(e)) / SR, f, amps) * e
    raise ValueError(f'모르는 음색 {timbre} (쓸 수 있는 것: {", ".join(TIMBRES)})')


def drum(kind, rng):
    if kind == 'kick':
        t = np.arange(int(0.3 * SR)) / SR
        return np.sin(2 * np.pi * np.cumsum(45 + 75 * np.exp(-t / 0.04)) / SR) * np.exp(-t / 0.12)
    if kind == 'snare':
        n = int(0.18 * SR); t = np.arange(n) / SR
        return (0.24 * band_noise(n, 1000, 8000, rng) + 0.5 * np.sin(2 * np.pi * 180 * t)) * np.exp(-t / 0.05)
    n = int(0.06 * SR); t = np.arange(n) / SR
    return 0.25 * band_noise(n, 7000, 16000, rng) * np.exp(-t / 0.012)


def place(buf, start, sig):
    n, end = len(buf), start + len(sig)
    if end <= n:
        buf[start:end] += sig
    else:  # 꼬리를 곡 앞으로 감는다 = 이음매 없는 반복 곡
        buf[start:] += sig[:n - start]
        buf[:end - n] += sig[n - start:]


def render(s, v):
    spb = 60 / s['bpm']
    n = int(round(v['bars'] * 4 * spb * SR))
    rng = np.random.default_rng(s.get('seed', 7))
    stems = {}
    for name, timbre, g, notes in v['voices']:
        buf = np.zeros(n)
        for b, d, m in notes:
            f = 440 * 2 ** ((m - 69) / 12)
            gate = d * spb * (0.95 if timbre == 'pad' else 1.0 if timbre == 'bass' else 0.92)
            place(buf, int(b * spb * SR), tone(timbre, f, gate, rng, s.get('breath', 0) if name == 'melody' else 0))
        stems[name] = buf * g
    db = np.zeros(n)
    for b, kind in v['drums']:
        place(db, int(b * spb * SR), drum(kind, rng))
    stems['drums'] = db * 0.35
    mix = sum(stems.values())
    norm = 0.891 / (np.max(np.abs(mix)) + 1e-12)  # 꼭대기 -1 dBFS
    mix = mix * norm * s.get('gain', 1.0)  # gain>1 = selftest 클리핑
    mel = stems['melody'] * norm
    cut = int(s.get('trim_beats', 0) * spb * SR)  # selftest 이음매
    if cut:
        mix, mel = mix[:-cut], mel[:-cut]
    return np.clip(mix, -1, 1), mel


def write_wav(path, x):
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())


def read_wav(p):
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(float) / 32768


def _vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def _track(ev):
    ev.sort(key=lambda e: (e[0], e[1]))
    data, last = b'', 0
    for t, _, msg in ev:
        data += _vlq(t - last) + msg
        last = t
    data += b'\x00\xff\x2f\x00'
    return b'MTrk' + struct.pack('>I', len(data)) + data


GM = {'recorder': 74, 'ocarina': 79, 'marimba': 12, 'chip': 80, 'pluck': 25, 'pad': 89, 'bell': 14, 'bass': 33}


def write_midi(path, v, bpm, tpq=480):
    trks = [_track([(0, 0, b'\xff\x51\x03' + struct.pack('>I', int(60e6 / bpm))[1:])])]
    for ch, (name, timbre, _, notes) in enumerate(v['voices'][:9]):
        ev = [(0, 0, bytes([0xC0 | ch, GM[timbre]]))]
        for b, d, m in notes:
            ev += [(int(b * tpq), 2, bytes([0x90 | ch, m, 90])), (int((b + d * 0.95) * tpq), 1, bytes([0x80 | ch, m, 0]))]
        trks.append(_track(ev))
    dm, ev = {'kick': 36, 'snare': 38, 'hat': 42}, []
    for b, kind in v['drums']:
        ev += [(int(b * tpq), 2, bytes([0x99, dm[kind], 90])), (int(b * tpq) + tpq // 4, 1, bytes([0x89, dm[kind], 0]))]
    trks.append(_track(ev))
    Path(path).write_bytes(b'MThd' + struct.pack('>HHH', 1, len(trks), tpq) + b''.join(trks))


# ---------------- 검사 (귀 대신 한 번 거르기) ----------------
TH = {'clip': 0.999, 'dc': 0.005, 'len_s': 0.01, 'noise_ratio': 10 ** -3.5, 'noise_flat': 0.30, 'noise_frac': 0.20}


def check(s, v, mix, mel):
    out = []
    for name, timbre, _, notes in v['voices']:
        if timbre == 'pad':
            continue
        for b, d, m in notes:
            bar, beat = int(b // 4), b % 4
            if name != 'bass' and not (beat in (0, 2) and d >= 1):
                continue  # 선율은 강박의 긴 음만 본다 (지나가는 음은 괜찮음)
            if m % 12 not in chord_pcs(s['chords'][bar])[1]:
                out.append(f"화음 이탈: {name} {bar + 1}마디 {beat + 1:g}박 {name_of(m)} (코드 {s['chords'][bar]})")
    nclip = int(np.sum(np.abs(mix) >= TH['clip']))
    if nclip:
        out.append(f'클리핑: 꽉 찬 샘플 {nclip}개')
    if abs(mix.mean()) > TH['dc']:
        out.append(f'DC 치우침 {mix.mean():.4f}')
    want = v['bars'] * 4 * 60 / s['bpm']
    if abs(len(mix) / SR - want) > TH['len_s']:
        out.append(f'루프 이음매: 길이 {len(mix) / SR:.3f}초 ≠ 악보 {want:.3f}초 (반복할 때 박이 밀림)')
    fr = np.lib.stride_tricks.sliding_window_view(mel, 2048)[::1024] * np.hanning(2048)
    P = np.abs(np.fft.rfft(fr, axis=1)) ** 2
    f = np.fft.rfftfreq(2048, 1 / SR)
    band = (f >= 2000) & (f <= 8000)
    E = P.sum(1)
    act = E > E.max() * 1e-4
    Pb = P[:, band] + 1e-20
    flat = np.exp(np.mean(np.log(Pb), 1)) / np.mean(Pb, 1)  # 배음 = 뾰족(≈0), 숨소리·쉿 = 평평(→1)
    noisy = (Pb.sum(1) / (E + 1e-20) > TH['noise_ratio']) & (flat > TH['noise_flat'])
    frac = float(noisy[act].mean()) if act.any() else 0.0
    if frac > TH['noise_frac']:
        out.append(f'선율 잡음(숨소리·쉿 소리): 잡음 프레임 {frac:.0%}')
    return out


# ---------------- 명령 ----------------
def run(scores, outdir, title):
    outdir.mkdir(parents=True, exist_ok=True)
    ff = shutil.which('ffmpeg')
    rows = []
    for s in scores:
        v = build(s)
        mix, mel = render(s, v)
        sid = s['id']
        write_wav(outdir / f'{sid}.wav', mix)
        write_midi(outdir / f'{sid}.mid', v, s['bpm'])
        # 검사는 저장한 파일을 다시 읽어서 한다 (저장 과정의 클리핑까지 잡게)
        iss = check(s, v, read_wav(outdir / f'{sid}.wav'), mel)
        audio = f'{sid}.wav'
        if ff:
            subprocess.run([ff, '-y', '-loglevel', 'error', '-i', str(outdir / f'{sid}.wav'), '-c:a', 'libvorbis',
                            '-q:a', '5', str(outdir / f'{sid}.ogg')], check=True)
            audio = f'{sid}.ogg'
        rows.append({'id': sid, 'name': s.get('name', ''), 'desc': s.get('desc', ''), 'audio': audio,
                     'issues': iss, 'spec': f"{s['bpm']} BPM · {s.get('timbre', 'recorder')} · {v['bars']}마디 {len(mix) / SR:.1f}초"})
        print(sid, iss or '이상 없음')
    (outdir / 'report.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    cards = ''.join(
        f"<div class=c><h3>{html.escape(r['id'])} {html.escape(r['name'])}</h3><p>{html.escape(r['desc'])}<br>{r['spec']}</p>"
        f"<audio controls loop preload=none src='{r['audio']}'></audio><ul>"
        + (''.join(f'<li>{html.escape(i)}</li>' for i in r['issues']) or '<li class=ok>기계 검사 이상 없음 — 이제 귀로</li>')
        + '</ul></div>' for r in rows)
    (outdir / 'listen.html').write_text(
        f"""<!DOCTYPE html><html lang=ko><meta charset=utf-8><title>{html.escape(title)}</title><style>
body{{font-family:'Malgun Gothic',sans-serif;background:#16181d;color:#e6e6e6;max-width:980px;margin:24px auto;padding:0 16px}}
.g{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}.c{{background:#22252c;border-radius:10px;padding:12px 14px}}
h3{{margin:0 0 4px}}p{{margin:0 0 8px;color:#aaa}}audio{{width:100%}}ul{{margin:6px 0;padding-left:18px;color:#f0a35e}}.ok{{color:#7bd88f}}
</style><h1>{html.escape(title)}</h1><p>반복 재생이 켜져 있다 — 끝→처음 이음매도 같이 들린다. 고른 것을 채팅에 이름으로 말하면 다음 단계로.</p>
<div class=g>{cards}</div></html>""", encoding='utf-8')
    print(f'듣기 페이지: {outdir / "listen.html"}' + ('' if ff else '  (ffmpeg 없음 → WAV 로 만듦)'))


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ('render', 'selftest'):
        print(__doc__ or open(__file__, encoding='utf-8').read().split('\n\n')[0])
        sys.exit(1)
    if sys.argv[1] == 'render':
        src = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
        base = src.get('base', {})
        scores = [{**base, **c} for c in src['candidates']]
        run(scores, Path(sys.argv[3]), src.get('title', '코드 BGM 후보'))
    else:
        ex = json.loads((Path(__file__).parent / '예시_후보.json').read_text(encoding='utf-8'))
        s0 = {**ex['base'], **ex['candidates'][0]}
        tests = [({'id': 'T0_깨끗', 'timbre': 'ocarina'}, None), ({'id': 'T1_숨소리', 'timbre': 'ocarina', 'breath': 0.25}, '선율 잡음'),
                 ({'id': 'T2_베이스이탈', 'bass_patch': {'15:2': 54}}, '화음 이탈'), ({'id': 'T3_클리핑', 'gain': 4.0}, '클리핑'),
                 ({'id': 'T4_이음매', 'trim_beats': 0.37}, '루프 이음매')]
        scores = [{**s0, **t, 'name': '', 'desc': f'기대: {e or "이상 없음"}'} for t, e in tests]
        run(scores, Path(sys.argv[2]), '검사기 자체 시험')
        rep = json.loads((Path(sys.argv[2]) / 'report.json').read_text(encoding='utf-8'))
        ok = all((not r['issues']) if e is None else any(i.startswith(e) for i in r['issues']) for r, (_, e) in zip(rep, tests))
        print('자체 시험', '통과' if ok else '실패 — 검사기를 믿지 말 것')
        sys.exit(0 if ok else 2)


if __name__ == '__main__':
    main()
