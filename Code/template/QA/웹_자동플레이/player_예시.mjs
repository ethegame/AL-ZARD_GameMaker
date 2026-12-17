// 입력 담당 예시 — 게임마다 이 파일을 복사해 고친다 (작업법.md 3절). playtest.mjs --player <이 파일>
// state = 게임의 window.__gm.state() 가 돌려준 값 (없으면 null). 화면 픽셀로 상태를 짐작하지 말고 state 를 본다
export default {
    held: new Set(),
    async setup(page) {
        // 메뉴를 넘겨야 하면 여기서: 예) await page.click('#start');
        await page.mouse.move(480, 270);
    },
    async press(page, want) {
        for (const k of this.held) if (!want.has(k)) { await page.keyboard.up(k); this.held.delete(k); }
        for (const k of want) if (!this.held.has(k)) { await page.keyboard.down(k); this.held.add(k); }
    },
    async tick(page, state, t) {
        if (!state || state.x === undefined) return;
        // 예: 목표 x 로 걸어간다. 실제 게임에선 "위험에서 멀어지기 · 목표 쪽으로 · 가끔 구르기" 처럼 사람이 할 법한 규칙을 몇 줄로
        const goal = 700;
        const want = new Set();
        if (state.x < goal - 10) want.add('KeyD');
        if (state.x > goal + 10) want.add('KeyA');
        await this.press(page, want);
    },
};
