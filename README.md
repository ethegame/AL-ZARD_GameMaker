# AL-ZARD_GameMaker

게임을 만드는 Windows · 맥 데스크톱 앱이에요. 오른쪽에 Claude 가 있고, 기획 · 프로그래밍 · 리소스 · QA 네 팀 칸에서 Claude 와 말로 게임을 만들어요. 엔진은 Godot · 웹(HTML5+JS) · Unity 중에서 골라요.

## 설치
이 저장소의 **Releases** 에서 최신 `AL-ZARD_GAMEMAKER-Setup-<버전>.exe` 를 받아 더블클릭해요 ("Windows의 PC 보호" 창이 뜨면 추가 정보 → 실행).
- 필요한 것(.NET 9 데스크톱 런타임 · WebView2)은 설치할 때 같이 깔려요.
- Claude Code 가 없으면 앱 오른쪽 칸이 설치 · 로그인 방법을 알려 줘요.
- 게임 엔진은 앱 프로그래밍 칸에서 준비해요: Godot 는 [Godot 받기] 한 번(약 90MB), Unity 는 [Unity Hub 설치] → Hub 에서 로그인(Personal 무료)하고 Unity 6 에디터 설치.

## 맥 (시험판)
Releases 의 `AL-ZARD_GAMEMAKER-mac-arm64-<버전>.zip` (애플 실리콘 M1~) 또는 `-mac-x64-` (인텔 맥) 을 받아 풀고, 나온 앱을 응용 프로그램 폴더로 옮겨요. 애플 공증을 안 받은 앱이라 처음 한 번 터미널에 이 한 줄이 필요해요:

    xattr -cr /Applications/AL-ZARD_GameMaker.app

자세한 건 zip 안의 `맥에서_처음_여는_법.txt`. macOS 12 이상. 맥에서는 Godot · Unity Hub 를 직접 받아 응용 프로그램 폴더에 두면 앱이 찾아 쓰고, ComfyUI 그림 도구 자동 설치는 아직 Windows 만이에요.

## 업데이트
새 판이 나오면 오른쪽 아래 [새 소식] 위에 **⬆ 업데이트** 버튼이 떠요. 누르면 받아서 설치하고 다시 켜져요 (맥은 새 zip 을 받아 주고, 앱 바꿔 넣기는 직접). 만든 프로젝트 · 게임 · 설정은 그대로예요.

## 폴더
- `Code/` 앱 소스
- 내 프로젝트 · 게임 = 문서\AL-ZARD_GAMEMAKER (맥은 ~/Documents/AL-ZARD_GAMEMAKER)
