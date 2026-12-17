// 게임 진입점: 캔버스·입력·게임 루프. 규칙 계산은 DOM 없는 별도 모듈로 나눠 두면 node 로 테스트할 수 있다.
const canvas = document.getElementById('game');
const ctx = canvas.getContext('2d');

// QA 자동 플레이가 읽는 창 (팀 문서 QA/웹_자동플레이/작업법.md 2절). 읽기만 당한다 — 이걸로 규칙이 바뀌면 안 된다.
// state() = 지금 장면·내 위치·체력 같은 것, over: true 면 한 판 끝. 사건은 gmEvent('이름') 로 남긴다 (맞음·얻음·새 적·고름 …)
window.__gm = { state: () => ({ scene: 'title', over: false }), events: [] };
function gmEvent(k, extra) {
    const list = window.__gm.events;
    list.push({ k, ...extra });
    if (list.length > 500) list.splice(0, list.length - 500);   // 아무도 안 읽어 갈 때 무한히 쌓이지 않게
}

// 지금 눌린 키 (event.code 기준)
const keys = new Set();
window.addEventListener('keydown', (event) => keys.add(event.code));
window.addEventListener('keyup', (event) => keys.delete(event.code));

// 규칙 갱신 자리: dt = 지난 프레임 이후 초
function update(dt) {
}

// 그리기 자리
function draw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#ddd';
    ctx.font = '24px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('새 게임', canvas.width / 2, canvas.height / 2);
}

// 게임 루프 (탭이 숨겨졌다 돌아와도 dt 가 튀지 않게 상한)
let last = performance.now();
function frame(now) {
    const dt = Math.min((now - last) / 1000, 0.1);
    last = now;
    update(dt);
    draw();
    requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
