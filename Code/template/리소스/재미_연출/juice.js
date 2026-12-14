// juice.js — 손맛 연출 모음 (웹 · Canvas 2D). AL-ZARD_GameMaker 가 들고 있는 파일 — 게임 폴더로 복사해 쓴다.
// 원리·출처 = 같은 폴더 작업법.md (Godot 판 juice.gd 와 같은 생각). 숫자는 시작값 — 게임마다 다시 잰다.
// 쓰는 법:
//   import { Juice } from "./juice.js";   (모듈이 아니면 window.Juice)
//   매 프레임:  const dt = Juice.step(realDt);   // 히트스톱 중엔 0 → 게임 갱신에 이 dt 를 쓴다
//               ctx.save(); Juice.applyCamera(ctx, canvas); ...게임 그리기... ; Juice.drawPops(ctx); ctx.restore();
//   사건마다:  Juice.shake(0.4) · Juice.hitstop(0.06) · Juice.pop(x, y, "+30", "#ffd34d")
//              s = Juice.squash(1.3, 0.7) → 그릴 때 s.x, s.y 를 scale 로 · f = Juice.flash() → f.v(0~1) 만큼 흰색을 덮어 그린다
const Juice = (() => {
  const cfg = { maxOffset: 20, maxRoll: 0.05, decay: 0.8, noiseSpeed: 20, enabled: true };
  let trauma = 0, t = 0, stop = 0;
  const tweens = [];
  const pops = [];

  // 부드러운 1차원 노이즈 (값 노이즈 + 부드러운 보간) — Math.random 그대로 쓰면 프레임마다 튄다
  const seed = Math.random() * 1000;
  const hash = (n) => { const s = Math.sin(n * 127.1 + seed) * 43758.5453; return (s - Math.floor(s)) * 2 - 1; };
  const noise = (x) => { const i = Math.floor(x), f = x - i, u = f * f * (3 - 2 * f); return hash(i) * (1 - u) + hash(i + 1) * u; };

  const easeOutElastic = (x) => x === 0 ? 0 : x === 1 ? 1 : Math.pow(2, -10 * x) * Math.sin((x * 10 - 0.75) * (2 * Math.PI) / 3) + 1;

  function step(realDt) {
    t += realDt;
    trauma = Math.max(0, trauma - cfg.decay * realDt);
    for (let i = tweens.length - 1; i >= 0; i--) {
      const w = tweens[i];
      w.age += realDt;
      if (w.update(Math.min(w.age / w.dur, 1))) tweens.splice(i, 1);
    }
    for (let i = pops.length - 1; i >= 0; i--) {
      const p = pops[i];
      p.age += realDt;
      if (p.age >= p.dur) pops.splice(i, 1);
    }
    if (stop > 0) { stop -= realDt; return 0; }
    return realDt;
  }

  // 흔들림 = 트라우마² (Eiserloh GDC 2016 방식) — 겹쳐도 상한 1, 큰 일일수록 급격히 세다
  function shake(amount) { if (cfg.enabled) trauma = Math.min(1, trauma + amount); }
  function applyCamera(ctx, canvas) {
    if (trauma <= 0) return;
    const s = trauma * trauma, k = t * cfg.noiseSpeed;
    const cx = canvas.width / 2, cy = canvas.height / 2;
    ctx.translate(cx, cy);
    ctx.rotate(cfg.maxRoll * s * noise(k + 200));
    ctx.translate(-cx + cfg.maxOffset * s * noise(k), -cy + cfg.maxOffset * s * noise(k + 100));
  }

  // 맞는 순간 멈춤 — 겹치면 긴 쪽 (연타에 게임이 얼지 않게)
  function hitstop(seconds) { stop = Math.max(stop, seconds); }

  // 찌그러졌다 탄력 있게 돌아오기 — 돌려받은 객체의 x·y 를 그릴 때 scale 로 쓴다
  function squash(toX = 1.3, toY = 0.7, dur = 0.18) {
    const s = { x: toX, y: toY };
    tweens.push({ age: 0, dur, update(p) { const e = easeOutElastic(p); s.x = toX + (1 - toX) * e; s.y = toY + (1 - toY) * e; return p >= 1; } });
    return s;
  }
  function punch(amount = 1.25, dur = 0.2) { return squash(amount, amount, dur); }

  // 번쩍 — 돌려받은 객체의 v(1→0) 만큼 흰색을 덮어 그린다 (globalCompositeOperation "source-atop" 등)
  function flash(dur = 0.08) {
    const f = { v: 1 };
    tweens.push({ age: 0, dur, update(p) { f.v = 1 - p; return p >= 1; } });
    return f;
  }

  // 튀는 숫자 — 작게 나와 커지고, 위로 뜨며, 끝 40% 동안 사라진다
  function pop(x, y, text, color = "#ffffff", size = 28, dur = 0.7) { pops.push({ x, y, text, color, size, dur, age: 0 }); }
  function drawPops(ctx) {
    for (const p of pops) {
      const r = p.age / p.dur;
      const grow = Math.min(p.age / 0.15, 1);
      const sc = 0.4 + 0.6 * (1 + 2.7 * Math.pow(grow - 1, 3) + 1.7 * Math.pow(grow - 1, 2));
      const yy = p.y - 48 * (1 - (1 - r) * (1 - r));
      ctx.save();
      ctx.globalAlpha = r < 0.6 ? 1 : 1 - (r - 0.6) / 0.4;
      ctx.translate(p.x, yy);
      ctx.scale(sc, sc);
      ctx.font = `bold ${p.size}px sans-serif`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.lineWidth = Math.max(p.size / 7, 2);
      ctx.strokeStyle = "rgba(0,0,0,0.85)";
      ctx.strokeText(p.text, 0, 0);
      ctx.fillStyle = p.color;
      ctx.fillText(p.text, 0, 0);
      ctx.restore();
    }
  }

  return { cfg, step, shake, applyCamera, hitstop, squash, punch, flash, pop, drawPops, get trauma() { return trauma; } };
})();

if (typeof window !== "undefined") window.Juice = Juice;
export { Juice };
