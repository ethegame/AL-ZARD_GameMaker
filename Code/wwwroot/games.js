// 프로그래밍 칸의 "플레이할 게임" (지금 프로젝트 게임 폴더의 Godot 프로젝트 · 웹 게임 · Unity 프로젝트). C# = Views/GameShelf.cs
const $ = (id) => document.getElementById(id);

function send(message) {
    Host.post(message);
}

// 엔진별 버튼: [라벨, 메시지, 설명, class]
function buttonsFor(engine) {
    if ('web' === engine) {
        // 웹 = 에디터 없음 ([▶] 는 기본 브라우저로 열기)
        return [
            ['▶ 플레이', 'game-run', '기본 브라우저로 열기 (게임 폴더를 이 PC 안에서만 잠깐 내줌)', 'play'],
            ['폴더', 'game-folder', '게임 폴더 열기', ''],
        ];
    }
    if ('unity' === engine) {
        // Unity = 에디터로 열고 플레이는 에디터 위 ▶
        return [
            ['▶ 에디터로 열기', 'game-run', 'Unity 에디터로 열기 — 플레이는 에디터 위쪽 ▶ 버튼', 'play'],
            ['폴더', 'game-folder', '게임 폴더 열기', ''],
        ];
    }
    return [
        ['▶ 플레이', 'game-run', '게임 실행', 'play'],
        ['에디터', 'game-edit', 'Godot 에디터로 열기', ''],
        ['폴더', 'game-folder', '프로젝트 폴더 열기', ''],
    ];
}

// tool = 그 엔진 실행 파일이 있나 (없으면 [폴더] 말고는 꺼짐), hint = 목록 아래 한 줄 (Unity 를 못 찾음 · 처음 열기 안내)
function renderGames(items, tool, emptyText, hint, engine, engineName) {
    // 프로그래밍 칸 머리에 엔진 표시 (프로젝트 없으면 비움)
    $('game-engine').textContent = engine ? `엔진: ${engineName}` : '';
    const list = $('game-list');
    list.innerHTML = '';
    const note = items.length > 0 ? (hint || '') : (emptyText || hint || '');
    $('game-empty').hidden = !note;
    $('game-empty').textContent = note;
    for (const game of items) {
        const li = document.createElement('li');
        const name = document.createElement('span');
        name.className = 'name';
        name.textContent = game.name;
        name.title = game.path;
        li.appendChild(name);
        for (const [label, t, title, cls] of buttonsFor(engine)) {
            const button = document.createElement('button');
            button.textContent = label;
            button.title = title;
            button.className = cls;
            button.disabled = 'game-folder' !== t && !tool;
            button.onclick = () => send({ t, path: game.path });
            li.appendChild(button);
        }
        list.appendChild(li);
    }
}

Host.on((message) => {
    switch (message.t) {
        case 'games': {
            renderGames(message.items, message.tool, message.empty, message.hint, message.engine, message.engineName);
            break;
        }
    }
});
