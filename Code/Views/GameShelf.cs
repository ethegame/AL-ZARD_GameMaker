using System.Diagnostics;
using System.IO;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using GameMaker.Core;
using GameMaker.Services;

namespace GameMaker.Views;

// 게임 칸: 지금 프로젝트의 게임(Godot 프로젝트 · 웹 index.html) 목록과 [▶ 플레이]·[에디터]·[폴더].
// 웹 게임 서버·목록 갱신 타이머는 이 클래스만 가진다 (11/26 MainWindow.Dev.cs 에서 분리). 메시지 연결은 MainWindow.Dev.cs
public sealed class GameShelf : IDisposable
{
    private const string GodotProjectFile = "project.godot";
    private const string WebIndexFile = "index.html";
    private static readonly string[] SkippedGameDirs = { "outputs", "workflows", "picked", "logs", "requests", ".godot" };
    private static readonly Regex GodotNamePattern = new(@"^config/name\s*=\s*""(.*)""", RegexOptions.Multiline);
    private static readonly Regex HtmlTitlePattern = new(@"<title>([^<]*)</title>", RegexOptions.IgnoreCase);

    private readonly AppConfig _config;
    private readonly string _dataDir;
    private readonly ClaudeTerminal _terminal;           // GameDir = 지금 프로젝트의 게임 폴더
    private readonly Func<Project?> _currentProject;
    private readonly Action<object> _post;
    private readonly Action<string> _postError;
    private readonly Action<string> _openUrl;
    private readonly WebGameServer _webServer = new(); // 웹 프로젝트 [▶ 플레이] 용 (누를 때 켬, 앱 종료 때 끔)
    // 30초 = 터미널 AI 가 게임 폴더를 만들면 칸에 저절로 나타나게 (폴더 2단계 훑기라 가벼움)
    private readonly DispatcherTimer _timer = new() { Interval = TimeSpan.FromSeconds(30) };

    public GameShelf(AppConfig config, string dataDir, ClaudeTerminal terminal, Func<Project?> currentProject,
        Action<object> post, Action<string> postError, Action<string> openUrl)
    {
        _config = config;
        _dataDir = dataDir;
        _terminal = terminal;
        _currentProject = currentProject;
        _post = post;
        _postError = postError;
        _openUrl = openUrl;
    }

    public void Start()
    {
        _timer.Tick += (_, _) => Post();
        _timer.Start();
    }

    // 창 최소화 중엔 폴더 훑기를 쉼 — 돌아오면 바로 한 번 맞춤 (MainWindow.OnMinimizedChanged, Windows 만)
    public void SetPaused(bool paused)
    {
        if (paused)
        {
            _timer.Stop();
            return;
        }

        _timer.Start();
        Post();
    }

    public void Dispose()
    {
        _timer.Stop();
        _webServer.Dispose();
    }

    // [▶ 플레이] — 웹은 브라우저, Godot 는 게임 실행, Unity 는 에디터로 열기 (플레이는 에디터의 ▶)
    public void Run(JsonNode message)
    {
        string dir = GameDir(message);
        if (IsWeb())
        {
            PlayWeb(dir);
            return;
        }

        if (IsUnity())
        {
            StartUnity(dir);
            return;
        }

        StartGodot(dir, editor: false);
    }

    public void Edit(JsonNode message)
    {
        if (IsWeb())
        {
            throw new InvalidOperationException("웹 프로젝트는 에디터가 없습니다 — [폴더] 로 여세요.");
        }

        if (IsUnity())
        {
            StartUnity(GameDir(message));
            return;
        }

        StartGodot(GameDir(message), editor: true);
    }

    // [폴더] — 검사한 게임 폴더 경로 (여는 건 부른 쪽)
    public string FolderOf(JsonNode message)
    {
        return GameDir(message);
    }

    // 지금 프로젝트의 게임 폴더 안(자신 또는 아래 2단계까지)에서 project.godot 이 있는 폴더 = 게임. 다른 프로젝트·공용 폴더는 안 봄.
    // 웹 프로젝트면 게임 폴더의 index.html 하나
    // Unity 프로젝트면 게임 폴더 자체가 늘 한 줄 (빈 폴더도 — 처음 에디터로 열 때 유니티가 프로젝트를 만든다)
    public void Post()
    {
        List<object> games = new();
        string gameRoot = _terminal.GameDir;
        bool isWeb = IsWeb();
        bool isUnity = IsUnity();
        string hint = "";
        if (isUnity && gameRoot.Length > 0 && Directory.Exists(gameRoot))
        {
            bool opened = File.Exists(Path.Combine(gameRoot, UnityVersionFile));
            string name = _currentProject()?.Name ?? Path.GetFileName(gameRoot);
            games.Add(new { path = gameRoot, name, folder = Path.GetRelativePath(_dataDir, gameRoot) });
            if (false == opened)
            {
                hint = "처음 [에디터로 열기] 를 누르면 Unity 가 이 폴더에 프로젝트를 만들어요 (몇 분 걸려요)";
            }
        }
        else if (isWeb && gameRoot.Length > 0 && Directory.Exists(gameRoot))
        {
            object? web = FindWebGame(gameRoot);
            if (null != web)
            {
                games.Add(web);
            }
        }
        else if (gameRoot.Length > 0 && Directory.Exists(gameRoot))
        {
            IEnumerable<string> dirs = File.Exists(Path.Combine(gameRoot, GodotProjectFile)) ? new[] { gameRoot } : FindGameDirs(gameRoot, depth: 2);
            foreach (string dir in dirs)
            {
                Match match = GodotNamePattern.Match(File.ReadAllText(Path.Combine(dir, GodotProjectFile)));
                games.Add(new { path = dir, name = match.Success ? match.Groups[1].Value : Path.GetFileName(dir), folder = Path.GetRelativePath(_dataDir, dir) });
            }
        }

        string engine = _currentProject()?.Engine ?? Project.DefaultEngine;
        string engineName = isWeb ? "웹" : Project.EngineLabel(engine);
        string empty = 0 == gameRoot.Length ? "프로젝트 없음 — [새 프로젝트]" : (isWeb ? "아직 index.html 없음 — 오른쪽 AI 에게 기획부터 시켜 보세요" : "아직 Godot 프로젝트 없음 — 오른쪽 AI 에게 기획부터 시켜 보세요");
        // tool = 그 엔진 실행 파일이 있나 (웹은 늘 true — 브라우저로 엶)
        // setup = 게임 칸 아래 준비 버튼 (games.js): godot = [Godot 받기] · unity-hub = [Unity Hub 설치] · unity-editor = [Unity Hub 열기] · "" = 없음 (EngineSetup 이 처리)
        bool tool = true;
        string setup = "";
        if (isUnity)
        {
            string unityExe = _config.ResolveUnityExe(gameRoot);
            tool = unityExe.Length > 0 && File.Exists(unityExe);
            if (false == tool)
            {
                bool hasHub = UnityHub.FindExe().Length > 0;
                hint = hasHub ? UnityEditorMissing : UnityHubMissing;
                setup = hasHub ? "unity-editor" : "unity-hub";
            }
        }
        else if (false == isWeb)
        {
            string godotExe = _config.ResolveGodotExe();
            tool = godotExe.Length > 0 && File.Exists(godotExe);
            if (false == tool && gameRoot.Length > 0)
            {
                hint = GodotMissing;
                setup = "godot";
            }
        }

        _post(new { t = "games", items = games, tool, empty, hint, setup, engine = gameRoot.Length > 0 ? engine : "", engineName });
    }

    private const string UnityVersionFile = "ProjectSettings/ProjectVersion.txt";
    // 1.6.0~ 설치기는 Godot 를 받지 않음 — 처음 Godot 프로젝트를 열면 여기서 [Godot 받기] (Services/GodotInstaller.cs)
    private const string GodotMissing = "Godot 프로젝트를 돌리려면 게임 엔진 Godot 가 필요해요 — 아래 [Godot 받기] 를 눌러 주세요 (약 90MB, 한 번만)";
    private const string UnityHubMissing = "Unity 프로젝트를 돌리려면 Unity Hub 와 Unity 6 에디터가 필요해요 — 아래 [Unity Hub 설치] 부터 눌러 주세요";
    private const string UnityEditorMissing = "Unity 에디터를 찾지 못했어요 — [Unity Hub 열기] 에서 로그인(Personal 무료)한 뒤 Installs 에서 Unity 6 에디터를 설치해 주세요";

    private static string UnityExeMissing()
    {
        return UnityHub.FindExe().Length > 0 ? UnityEditorMissing : UnityHubMissing;
    }

    private bool IsWeb()
    {
        return true == _currentProject()?.IsWeb;
    }

    private bool IsUnity()
    {
        return true == _currentProject()?.IsUnity;
    }

    // 웹 게임 = 게임 폴더의 index.html (바로 그 폴더만). <title> 이 있으면 이름으로, 없으면 프로젝트 이름
    private object? FindWebGame(string gameRoot)
    {
        string index = Path.Combine(gameRoot, WebIndexFile);
        if (false == File.Exists(index))
        {
            return null;
        }

        Match title = HtmlTitlePattern.Match(File.ReadAllText(index));
        string name = title.Success && title.Groups[1].Value.Trim().Length > 0 ? title.Groups[1].Value.Trim() : (_currentProject()?.Name ?? Path.GetFileName(gameRoot));
        return new { path = gameRoot, name, folder = Path.GetRelativePath(_dataDir, gameRoot) };
    }

    // 게임 폴더를 127.0.0.1 서버로 내주고 기본 브라우저로 연다 (file:// 은 ES 모듈·fetch 가 막힘)
    private void PlayWeb(string gameRoot)
    {
        string url = _webServer.Serve(gameRoot, _currentProject()?.Id ?? "");
        _openUrl(url);
        if (_webServer.UsedFallbackPort)
        {
            _postError("이번엔 게임 저장이 따로 보일 수 있습니다 (늘 쓰던 포트가 사용 중이라 다른 포트로 열었습니다)");
        }
    }

    private static IEnumerable<string> FindGameDirs(string root, int depth)
    {
        foreach (string dir in Directory.GetDirectories(root))
        {
            if (SkippedGameDirs.Contains(Path.GetFileName(dir), StringComparer.OrdinalIgnoreCase))
            {
                continue;
            }

            if (File.Exists(Path.Combine(dir, GodotProjectFile)))
            {
                yield return dir;
                continue;
            }

            if (depth > 1)
            {
                foreach (string child in FindGameDirs(dir, depth - 1))
                {
                    yield return child;
                }
            }
        }
    }

    // JS 가 보낸 경로는 지금 프로젝트의 게임 폴더 아래만 허용 (웹 = 게임 폴더 자체이고 index.html 이 있어야 함, Unity = 게임 폴더 자체)
    private string GameDir(JsonNode message)
    {
        string dir = Path.GetFullPath(message["path"]?.GetValue<string>() ?? "");
        string gameRoot = _terminal.GameDir;
        string rootPrefix = gameRoot.Length > 0 ? Path.GetFullPath(gameRoot).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar : "";
        if (IsUnity())
        {
            bool isRoot = rootPrefix.Length > 0 && string.Equals(dir.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar, rootPrefix, StringComparison.OrdinalIgnoreCase);
            if (false == isRoot || false == Directory.Exists(dir))
            {
                throw new InvalidOperationException($"게임 폴더가 아닙니다: {dir}");
            }

            return dir;
        }

        bool insideProject = rootPrefix.Length > 0 && (dir + Path.DirectorySeparatorChar).StartsWith(rootPrefix, StringComparison.OrdinalIgnoreCase);
        string marker = IsWeb() ? WebIndexFile : GodotProjectFile;
        if (false == insideProject || false == File.Exists(Path.Combine(dir, marker)))
        {
            throw new InvalidOperationException($"게임 프로젝트가 아닙니다: {dir}");
        }

        return dir;
    }

    private void StartGodot(string projectDir, bool editor)
    {
        string exe = _config.ResolveGodotExe();
        if (0 == exe.Length || false == File.Exists(exe))
        {
            throw new InvalidOperationException(GodotMissing);
        }

        ProcessStartInfo info = new(exe) { WorkingDirectory = projectDir, UseShellExecute = false };
        if (editor)
        {
            info.ArgumentList.Add("--editor");
        }

        info.ArgumentList.Add("--path");
        info.ArgumentList.Add(projectDir);
        Process.Start(info);
    }

    // Unity 에디터로 게임 폴더 열기 (빈 폴더면 유니티가 새 프로젝트를 만든다). 이미 열려 있으면 두 번째 에디터를 띄우지 않고 알림
    private void StartUnity(string projectDir)
    {
        string exe = _config.ResolveUnityExe(projectDir);
        if (0 == exe.Length || false == File.Exists(exe))
        {
            throw new InvalidOperationException(UnityExeMissing());
        }

        if (IsUnityProjectOpen(projectDir))
        {
            throw new InvalidOperationException("이 게임은 이미 Unity 에디터에 열려 있어요 — 작업 표시줄에서 Unity 창을 찾아 주세요.");
        }

        string wanted = UnityEditors.ProjectVersion(projectDir);
        string running = Path.GetFileName(Path.GetDirectoryName(Path.GetDirectoryName(exe)) ?? "") ?? "";
        if (wanted.Length > 0 && false == string.Equals(wanted, running, StringComparison.OrdinalIgnoreCase))
        {
            // 열기는 하되 알림 — 유니티가 판 올리기 확인창을 띄운다
            _postError($"이 게임은 Unity {wanted} 로 만들었는데 그 판이 없어 {running} 로 엽니다 (Unity 가 판을 올릴지 물어봐요)");
        }

        ProcessStartInfo info = new(exe) { WorkingDirectory = projectDir, UseShellExecute = false };
        info.ArgumentList.Add("-projectPath");
        info.ArgumentList.Add(projectDir);
        Process.Start(info);
    }

    // 에디터가 열고 있으면 Temp\UnityLockfile 을 잠가 둔다 — 열어 보아 잠겨 있으면 열린 것
    private static bool IsUnityProjectOpen(string projectDir)
    {
        string lockFile = Path.Combine(projectDir, "Temp", "UnityLockfile");
        if (false == File.Exists(lockFile))
        {
            return false;
        }

        try
        {
            using FileStream stream = new(lockFile, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            return false;
        }
        catch (IOException)
        {
            return true;
        }
        catch (UnauthorizedAccessException)
        {
            return false;
        }
    }
}
