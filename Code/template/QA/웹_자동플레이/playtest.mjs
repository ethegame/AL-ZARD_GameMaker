// 웹 게임 자동 플레이 시험 — 헤드리스 브라우저로 한 판 돌리며 화면·사건을 모은다 (작업법.md 같은 폴더)
// 쓰기: node playtest.mjs <게임 폴더> <출력 폴더> [--seconds 180] [--shot 10] [--player <js>] [--moment 이름,이름] [--query a=1]
// 필요: Node 20+, playwright-core (PW_DIR 환경 변수 = 그 node_modules 폴더), 설치된 Edge 또는 Chrome (브라우저를 따로 받지 않는다)
// 게임 파일은 바꾸지 않는다. 서버·포트를 열지 않는다 (가짜 주소 http://game.local 로 게임 폴더를 내줌, 바깥 주소는 전부 막음)
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';

// ---------- 인자 ----------
const argv = process.argv.slice(2);
const opt = (name, def) => { const i = argv.indexOf('--' + name); return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : def; };
const [GAME, OUT] = argv.filter((a, i) => !a.startsWith('--') && !(i > 0 && argv[i - 1].startsWith('--')));
if (!GAME || !OUT || !fs.existsSync(path.join(GAME, 'index.html'))) {
    console.error('쓰기: node playtest.mjs <게임 폴더(index.html 있는)> <출력 폴더> [--seconds 180] [--shot 10] [--player <js>] [--moment 이름,이름] [--query a=1]');
    process.exit(2);
}
const SECONDS = +opt('seconds', 180), SHOT = +opt('shot', 10), MOMENTS = (opt('moment', '') || '').split(',').filter(Boolean);
const QUERY = opt('query', 'autoplay=1');

let chromium;
try { chromium = createRequire((process.env.PW_DIR || path.join(process.cwd(), 'node_modules')) + '/')('playwright-core').chromium; }
catch { console.error('playwright-core 를 못 찾음 — 작업법.md 1절대로 설치하고 PW_DIR 을 그 node_modules 폴더로'); process.exit(3); }

const ROOT = path.resolve(GAME), SHOTS = path.join(OUT, 'shots');
fs.mkdirSync(SHOTS, { recursive: true });
const ORIGIN = 'http://game.local';
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8', '.css': 'text/css', '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif', '.svg': 'image/svg+xml', '.wav': 'audio/wav', '.ogg': 'audio/ogg', '.mp3': 'audio/mpeg', '.woff2': 'font/woff2', '.ttf': 'font/ttf' };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const T0 = Date.now(), now = () => +((Date.now() - T0) / 1000).toFixed(2);
const errors = [], events = [], states = [], shots = [];

// ---------- 브라우저 (설치된 Edge → Chrome) ----------
let browser = null;
for (const channel of ['msedge', 'chrome']) {
    try { browser = await chromium.launch({ channel, headless: true, args: ['--autoplay-policy=no-user-gesture-required'] }); console.log('브라우저:', channel); break; } catch { }
}
if (!browser) { console.error('Edge·Chrome 둘 다 못 띄움'); process.exit(4); }
const ctx = await browser.newContext({ viewport: { width: +opt('width', 960), height: +opt('height', 540) } });
await ctx.route('**/*', (route) => {
    const u = new URL(route.request().url());
    if (u.origin !== ORIGIN) return route.abort();
    let p = decodeURIComponent(u.pathname); if (p === '/') p = '/index.html';
    const f = path.normalize(path.join(ROOT, p));
    if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) return route.fulfill({ status: 404, body: 'not found' });
    return route.fulfill({ status: 200, contentType: TYPES[path.extname(f).toLowerCase()] || 'application/octet-stream', body: fs.readFileSync(f) });
});
const page = await ctx.newPage();
page.on('console', (m) => { if (m.type() === 'error') errors.push({ t: now(), text: m.text().slice(0, 300) }); });
page.on('pageerror', (e) => errors.push({ t: now(), text: String(e).slice(0, 300) }));

// ---------- 입력 담당 (게임마다 --player 로 바꿔 끼움. 없으면 무작위) ----------
let player = {
    async setup(pg) { await pg.mouse.move(480, 270); },
    held: [],
    async tick(pg, state) {
        if (Math.random() < 0.15) {
            for (const k of this.held) await pg.keyboard.up(k);
            this.held = [['KeyW', 'KeyS', ''][Math.random() * 3 | 0], ['KeyA', 'KeyD', ''][Math.random() * 3 | 0]].filter(Boolean);
            for (const k of this.held) await pg.keyboard.down(k);
        }
        if (Math.random() < 0.05) await pg.keyboard.press('Space');
    },
};
if (opt('player')) player = (await import(pathToFileURL(path.resolve(opt('player'))).href)).default;

// ---------- 한 판 ----------
await page.goto(ORIGIN + '/' + (QUERY ? '?' + QUERY : ''));
await sleep(500);
const hasHook = await page.evaluate(() => !!(window.__gm && typeof window.__gm.state === 'function' && Array.isArray(window.__gm.events)));
if (player.setup) await player.setup(page);
let nextShot = 0, over = false;
const shot = async (tag) => { const f = String(shots.length + 1).padStart(2, '0') + '_' + tag + '.png'; await page.screenshot({ path: path.join(SHOTS, f) }); shots.push({ t: now(), file: f }); };
while (now() < SECONDS) {
    let state = null;
    if (hasHook) {
        const r = await page.evaluate(() => { let s = null; try { s = window.__gm.state(); } catch (e) { s = { error: String(e) }; } return { s: JSON.parse(JSON.stringify(s ?? null)), ev: window.__gm.events.splice(0) }; });
        state = r.s; const t = now();
        for (const e of r.ev) events.push({ t, ...(typeof e === 'string' ? { k: e } : e) });
        if (states.length === 0 || t - states[states.length - 1].t >= 1) states.push({ t, s: state });
        if (state && state.over) { over = true; break; }
    }
    if (now() >= nextShot) { await shot('t' + Math.round(now())); nextShot = now() + SHOT; }
    await player.tick(page, state, now());
    await sleep(100);
}
await shot(over ? 'over' : 'end');

// 흑백 세 장 (그림 검사: 위험·길·플레이어가 명도만으로 갈리나) — 1/4·1/2·3/4 지점
const grayPage = await ctx.newPage();
for (const s of [shots[Math.floor(shots.length / 4)], shots[Math.floor(shots.length / 2)], shots[Math.floor(shots.length * 3 / 4)]].filter((v, i, a) => v && a.indexOf(v) === i)) {
    const b64 = fs.readFileSync(path.join(SHOTS, s.file)).toString('base64');
    await grayPage.setContent(`<body style="margin:0;background:#000"><img style="filter:grayscale(1);display:block" src="data:image/png;base64,${b64}"></body>`);
    await grayPage.screenshot({ path: path.join(SHOTS, 'gray_' + s.file) });
}
await browser.close();

// ---------- 정리: 재미 진단 ②④⑤⑥ 재료 ----------
const dur = now();
const L = [];
L.push(`# 자동 플레이 결과 — ${new Date().toISOString().slice(0, 16).replace('T', ' ')}`, '');
L.push(`- 게임: ${ROOT} · 시간 ${dur.toFixed(0)}초 · 끝: ${over ? '게임이 over 를 알림' : '시간 상한'} · 스크린샷 ${shots.length}장(${SHOT}초마다) + 흑백 3장 · 콘솔 오류 ${errors.length}`);
if (!hasHook) {
    L.push('', '**사건 고리(window.__gm) 없음** → ②빈 시간 ④같은 박자 ⑤그 한 순간 ⑥새것은 이 결과로 판정 불가. 화면 장으로 ③그림 검사만. 게임에 고리를 붙이는 법 = 작업법.md 2절.');
} else {
    const kinds = {}; for (const e of events) (kinds[e.k] ||= []).push(e.t);
    const ts = [0, ...events.map((e) => e.t), dur];
    let gap = 0, at = 0; for (let i = 1; i < ts.length; i++) if (ts[i] - ts[i - 1] > gap) { gap = ts[i] - ts[i - 1]; at = ts[i - 1]; }
    const third = (a, b) => events.filter((e) => e.t >= a && e.t < b);
    const parts = [[0, Math.min(30, dur / 3)], [Math.min(30, dur / 3), Math.max(dur - 30, dur * 2 / 3)], [Math.max(dur - 30, dur * 2 / 3), dur + 1]];
    L.push('', `## ② 빈 시간`, `- 사건 ${events.length}개. 가장 긴 빈 구간 = ${gap.toFixed(1)}초 (${at.toFixed(0)}초부터)`);
    L.push('', `## ④ 같은 박자 (처음 30초 / 중간 / 끝 30초)`);
    for (const [i, [a, b]] of parts.entries()) {
        const ev = third(a, b), len = Math.max(1, Math.min(b, dur) - a), mix = {};
        for (const e of ev) mix[e.k] = (mix[e.k] || 0) + 1;
        L.push(`- ${['처음', '중간', '끝'][i]} ${a.toFixed(0)}~${Math.min(b, dur).toFixed(0)}초: 초당 ${(ev.length / len).toFixed(2)}개 · ${Object.entries(mix).sort((x, y) => y[1] - x[1]).map(([k, n]) => k + ' ' + n).join(', ') || '없음'}`);
    }
    L.push('', `## ⑤ 그 한 순간 (--moment ${MOMENTS.join(',') || '안 줌'})`);
    if (MOMENTS.length) for (const m of MOMENTS) L.push(`- ${m}: ${(kinds[m] || []).length}번 · ${(kinds[m] || []).map((t) => t.toFixed(0) + '초').join(', ') || '0번 → 불합격 후보'}`);
    else L.push('- 기획이 적은 "느껴지는 한 순간" 의 사건 이름을 --moment 로 주면 센다');
    L.push('', `## ⑥ 새것 (사건 종류가 처음 나온 때)`);
    const first = Object.entries(kinds).map(([k, t]) => [k, t[0]]).sort((a, b) => a[1] - b[1]);
    for (const [k, t] of first) L.push(`- ${t.toFixed(0)}초 ${k} (모두 ${kinds[k].length}번)`);
    L.push(`- 1분 뒤에 처음 나온 종류 ${first.filter(([, t]) => t >= 60).length}개 · 3분 뒤 ${first.filter(([, t]) => t >= 180).length}개`);
}
if (errors.length) L.push('', '## 콘솔 오류', ...errors.slice(0, 20).map((e) => `- ${e.t}초 ${e.text}`));
L.push('', '한계: 소리는 못 듣는다(헤드리스). 입력이 무작위면 "플레이어의 판" 이 아니라 "옆에서 본 판" 이다 — 작업법.md 3절.');
fs.writeFileSync(path.join(OUT, 'summary.md'), L.join('\n'));
fs.writeFileSync(path.join(OUT, 'timeline.json'), JSON.stringify({ hasHook, over, seconds: dur, events, states, shots, errors }, null, 1));
console.log(L.join('\n'));
