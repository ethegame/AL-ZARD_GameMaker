using System.Diagnostics;
using GameMaker.Core;
using GameMaker.Services;

namespace GameMaker.Views;

// 게임 엔진 준비 — 게임 칸의 [Godot 받기]·[취소]·[Unity Hub 설치]·[Unity Hub 열기] (2026-12-07, 설치기에서 앱으로 옮김).
// 어느 버튼을 보일지는 GameShelf.Post 의 setup 칸이 정하고, 이 클래스는 누른 뒤 일만 한다. 끝나면 onChanged(= GameShelf.Post) 로 게임 칸을 다시 맞춤.
// 화면에 보내는 것 = engine-setup {busy, text, percent(0~100 | -1), error}
public sealed class EngineSetup : IDisposable
{
    private readonly GodotInstaller _godot = new();
    private readonly Dispatcher _dispatcher;
    private readonly Action<object> _post;
    private readonly Action<string> _log;
    private readonly Action<string> _openUrl;
    private readonly Action _onChanged;
    private CancellationTokenSource? _cancel; // null = Godot 받는 중 아님 (UI 스레드에서만)
    private bool _macPageOpened;              // 맥: 이번 실행에서 Godot 내려받기 페이지를 이미 열었음 (다시 누르면 찾기만)
    private const string GodotMacPage = "https://godotengine.org/download/macos/";

    public EngineSetup(Dispatcher dispatcher, Action<object> post, Action<string> log, Action<string> openUrl, Action onChanged)
    {
        _dispatcher = dispatcher;
        _post = post;
        _log = log;
        _openUrl = openUrl;
        _onChanged = onChanged;
    }

    // 메시지가 이 클래스 것이면 처리하고 true
    public bool OnMessage(string type)
    {
        switch (type)
        {
            case "engine-godot-install": {
                _ = InstallGodotAsync();
                return true;
            }
            case "engine-godot-cancel": {
                _cancel?.Cancel();
                return true;
            }
            case "engine-unity-hub-install": {
                InstallUnityHub();
                return true;
            }
            case "engine-unity-hub-open": {
                OpenUnityHub();
                return true;
            }
            default: {
                return false;
            }
        }
    }

    public void Dispose()
    {
        // 받는 중 앱을 끄면 받기를 끊음 (반쪽 폴더는 GodotInstaller 가 지우거나 다음 받기 때 먼저 지움)
        _cancel?.Cancel();
        _godot.Dispose();
    }

    private async Task InstallGodotAsync()
    {
        if (null != _cancel || _godot.IsBusy)
        {
            return;
        }

        // 맥 (1.8.0): 자동 받기 대신 공식 내려받기 페이지 → 사용자가 Godot.app 을 응용 프로그램 폴더로 옮김 → 버튼을 다시 누르면 찾음 (AppConfig.ResolveGodotExe)
        if (false == OperatingSystem.IsWindows())
        {
            if (false == _macPageOpened)
            {
                _macPageOpened = true;
                _openUrl(GodotMacPage);
            }

            PostState(busy: false, text: "브라우저에서 Godot 를 받아 Godot.app 을 응용 프로그램 폴더로 옮겨 주세요. 옮긴 뒤 이 버튼을 다시 누르면 찾아요.", percent: -1, error: "");
            _onChanged();
            return;
        }

        CancellationTokenSource cancel = new();
        _cancel = cancel;
        PostState(busy: true, text: $"Godot {GodotInstaller.Version} 받는 중…", percent: -1, error: "");

        // 진행 알림은 일하는 스레드에서 옴 → UI 줄로
        void Report(string text, double percent)
        {
            _dispatcher.BeginInvoke(() => PostState(busy: true, text, percent, error: ""));
        }

        try
        {
            string? error = await Task.Run(() => _godot.InstallAsync(Report, cancel.Token));
            PostState(busy: false, text: "", percent: -1, error: error ?? "");
        }
        catch (OperationCanceledException)
        {
            PostState(busy: false, text: "", percent: -1, error: "취소했어요. 받다 만 파일은 지웠어요.");
        }
        catch (Exception ex)
        {
            _log("Godot 받기 실패: " + ex);
            PostState(busy: false, text: "", percent: -1, error: $"Godot 를 받지 못했어요: {ex.Message}");
        }
        finally
        {
            _cancel = null;
            cancel.Dispose();
            _onChanged();
        }
    }

    // winget 창을 띄우고, 그 창이 닫히면 게임 칸을 다시 맞춤 (Hub 가 생겼으면 [Unity Hub 열기] 로 바뀜)
    private void InstallUnityHub()
    {
        Process? process = UnityHub.StartInstall();
        if (null == process)
        {
            _openUrl(UnityHub.DownloadPage);
            PostState(busy: false, text: "", percent: -1, error: "이 PC 에서 자동 설치를 못 해서 Unity 내려받기 페이지를 열었어요 — Unity Hub 를 받아 깔아 주세요.");
            return;
        }

        PostState(busy: false, text: "새 창에서 Unity Hub 를 까는 중이에요 (\"예\" 를 눌러 주세요). 다 깔리면 [Unity Hub 열기] 가 나와요.", percent: -1, error: "");
        _ = WatchAsync(process);
    }

    private async Task WatchAsync(Process process)
    {
        try
        {
            await process.WaitForExitAsync();
        }
        catch (InvalidOperationException)
        {
            // 이미 끝남
        }
        finally
        {
            process.Dispose();
        }

        _dispatcher.BeginInvoke(() =>
        {
            bool installed = UnityHub.FindExe().Length > 0;
            PostState(busy: false, text: "", percent: -1, error: installed ? "" : "Unity Hub 가 아직 안 보여요. 창에 나온 글을 확인하고 다시 눌러 주세요.");
            _onChanged();
        });
    }

    private void OpenUnityHub()
    {
        string hub = UnityHub.FindExe();
        if (0 == hub.Length)
        {
            _onChanged();
            return;
        }

        UnityHub.Open(hub);
        PostState(busy: false, text: "Unity Hub 에서 로그인(Personal 무료)한 뒤 Installs → Install Editor 에서 Unity 6 을 깔아 주세요. 다 깔리면 여기 버튼이 켜져요.", percent: -1, error: "");
    }

    private void PostState(bool busy, string text, double percent, string error)
    {
        _post(new { t = "engine-setup", busy, text, percent, error });
    }
}
