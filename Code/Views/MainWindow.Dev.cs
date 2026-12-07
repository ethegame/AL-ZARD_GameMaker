using System.IO;
using System.Text.Json.Nodes;
using GameMaker.Core;
using GameMaker.Services;

namespace GameMaker.Views;

// 개발 쪽: 메시지 나눔 (터미널·엔진 = TerminalSession, 게임 칸 = GameShelf, 프로젝트 = MainWindow.Projects.cs, 팀 = MainWindow.Teams.cs).
// 앱 자체 업데이트는 새 버전 설치 파일로 한다 (설치 = 업데이트, 데이터 폴더는 그대로) — 앱 안에서 다시 빌드·교체하는 길은 없다.
public partial class MainWindow
{
    private readonly ClaudeTerminal _terminal;  // 띄우기는 TerminalSession 이, 게임 폴더·팀 문서 경로는 여기서도 읽음
    private readonly GameShelf _games;          // 게임 목록·[▶ 플레이]·웹 서버·목록 타이머 (만드는 곳 = MainWindow 생성자)
    private readonly EngineSetup _engineSetup;  // 게임 칸의 [Godot 받기]·[Unity Hub 설치·열기] (만드는 곳 = MainWindow 생성자)
    private readonly DispatcherTimer _workflowDebounce = new() { Interval = TimeSpan.FromMilliseconds(500) };
    private FileSystemWatcher? _workflowWatcher;

    private void InitializeDev()
    {
        InitializeProjects();

        // 터미널 claude 가 workflows/ 를 고치면 목록·폼 다시 읽기
        _workflowWatcher = new FileSystemWatcher(_workflows.Folder, "*.json") { EnableRaisingEvents = true };
        FileSystemEventHandler changed = (_, _) => Dispatcher.BeginInvoke(() =>
        {
            _workflowDebounce.Stop();
            _workflowDebounce.Start();
        });
        _workflowWatcher.Created += changed;
        _workflowWatcher.Changed += changed;
        _workflowWatcher.Deleted += changed;
        _workflowWatcher.Renamed += (sender, e) => changed(sender, e);
        _workflowDebounce.Tick += (_, _) =>
        {
            _workflowDebounce.Stop();
            PostWorkflowList(null);
            Post(new { t = "wf-changed" });
        };

        _games.Start();
        InitializeTeams();
    }

    private void DisposeDev()
    {
        _games.Dispose();
        _engineSetup.Dispose();
        DisposeTeams();
        _workflowWatcher?.Dispose();
        _terminal.Dispose();
    }

    private void OnDevMessage(string type, JsonNode message)
    {
        if (_session.OnMessage(type, message) || _engineSetup.OnMessage(type))
        {
            return;
        }

        switch (type)
        {
            case "games": {
                _games.Post();
                break;
            }
            case "game-run": {
                _games.Run(message);
                break;
            }
            case "game-edit": {
                _games.Edit(message);
                break;
            }
            case "game-folder": {
                OpenShell(_games.FolderOf(message));
                break;
            }
            case "projects":
            case "project-select":
            case "project-new":
            case "project-delete": {
                OnProjectMessage(type, message);
                break;
            }
            default: {
                OnTeamMessage(type, message);
                break;
            }
        }
    }
}
