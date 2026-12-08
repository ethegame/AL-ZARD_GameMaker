// 프로그래밍 칸의 "플레이할 게임" (지금 프로젝트 게임 폴더의 Godot 프로젝트 · 웹 게임 · Unity 프로젝트) + 엔진 준비 버튼. C# = Views/GameShelf.cs · Views/EngineSetup.cs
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


// 엔진 준비 (C# = Views/EngineSetup.cs). setup = games 메시지가 정함: godot · unity-hub · unity-editor · '' (필요 없음)
const SETUP_BUTTONS = {
    'godot': 'mac' === Host.os
        ? ['Godot 받기', 'engine-godot-install', 'Godot 내려받기 페이지를 열어요 — 받은 Godot.app 을 응용 프로그램 폴더로 옮긴 뒤 다시 누르면 찾아요']
        : ['Godot 받기', 'engine-godot-install', '게임 엔진 Godot 4.7.2 를 이 앱 폴더에 받아요 (약 90MB, 공식 파일인지 확인한 뒤 풀어요)'],
    'unity-hub': 'mac' === Host.os
        ? ['Unity Hub 설치', 'engine-unity-hub-install', 'Unity 내려받기 페이지를 열어요 — Unity Hub 를 받아 응용 프로그램 폴더에 깔아 주세요']
        : ['Unity Hub 설치', 'engine-unity-hub-install', 'Windows 앱 설치기(winget)로 Unity Hub 를 깔아요 — 새 창이 뜨고 "예" 를 눌러야 할 수 있어요'],
    'unity-editor': ['Unity Hub 열기', 'engine-unity-hub-open', 'Unity Hub 를 열어요 — 로그인한 뒤 Installs 에서 Unity 6 에디터를 깔아 주세요'],
};
let setupKind = '';
let setupState = { busy: false, text: '', percent: -1, error: '' };

function renderSetup() {
    const button = SETUP_BUTTONS[setupKind];
    const text = setupState.error || setupState.text;
    // 받는 중이면 프로젝트를 바꿔도 진행 줄은 계속 보임
    $('game-setup').hidden = !button && !setupState.busy && !text;
    $('game-setup-btn').hidden = !button;
    if (button) {
        $('game-setup-btn').textContent = button[0];
        $('game-setup-btn').title = button[2];
    }
    $('game-setup-btn').disabled = setupState.busy;
    $('game-setup-cancel').hidden = !setupState.busy;
    $('game-setup-text').textContent = text;
    $('game-setup-text').classList.toggle('error', !!setupState.error);
}

$('game-setup-btn').onclick = () => {
    const button = SETUP_BUTTONS[setupKind];
    if (button) {
        setupState = { busy: false, text: '', percent: -1, error: '' };
        renderSetup();
        send({ t: button[1] });
    }
};
$('game-setup-cancel').onclick = () => send({ t: 'engine-godot-cancel' });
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
            // 필요한 준비가 바뀌었으면(끝났거나 다음 단계) 지난 안내·실패 글을 지움 — 받는 중이면 진행 줄은 그대로
            const nextKind = message.setup || '';
            if (nextKind !== setupKind && !setupState.busy) {
                setupState = { busy: false, text: '', percent: -1, error: '' };
            }
            setupKind = nextKind;
            renderSetup();
            break;
        }
        case 'engine-setup': {
            setupState = { busy: message.busy, text: message.text || '', percent: message.percent, error: message.error || '' };
            renderSetup();
            break;
        }
    }
});
