using GameMaker.Core;
using GameMaker.Services;

namespace GameMaker.Views;

// 그림 도구(ComfyUI) 자동 설치 — 화면 [설치 방법] 창(index.html #comfy-guide, wwwroot/comfy.js)의 [설치하기]·[취소].
// 설치 절차 = Services/ComfyInstaller.cs, 끝나면 onInstalled(= MainWindow.SetComfyRootAsync) 로 설정 저장 + 서버 시작.
// 설치 상태(진행 중·취소 토큰)는 이 클래스만 가진다 — MainWindow 는 메시지만 넘김 (11/26 partial 에서 분리)
public sealed class ComfySetup : IDisposable
{
    private readonly ComfyInstaller _installer = new();
    private readonly Dispatcher _dispatcher;
    private readonly Action<object> _post;
    private readonly Action<string> _log;
    private readonly Func<string, string?, Task> _onInstalled;
    private CancellationTokenSource? _cancel; // null = 설치 중 아님 (UI 스레드에서만 접근)

    public ComfySetup(Dispatcher dispatcher, Action<object> post, Action<string> log, Func<string, string?, Task> onInstalled)
    {
        _dispatcher = dispatcher;
        _post = post;
        _log = log;
        _onInstalled = onInstalled;
    }

    // 창을 열 때: 그래픽카드·여유 공간·받을 판을 미리 보여 줌
    public async Task CheckAsync()
    {
        if (null != _cancel)
        {
            return;
        }

        ComfyInstaller.Plan plan = await Task.Run(() => _installer.CheckAsync(CancellationToken.None));
        PostPlan(plan);
    }

    // [설치하기]: 다시 확인 → 받기·풀기·옮기기 → 저장·서버 시작. 진행은 comfy-install-progress, 실패·취소는 comfy-install-done ok=false
    public async Task InstallAsync()
    {
        if (null != _cancel || _installer.IsBusy)
        {
            return;
        }

        CancellationTokenSource cancel = new();
        _cancel = cancel;
        _post(new { t = "comfy-install-progress", stage = "check", text = "확인 중…", percent = -1 });
        try
        {
            ComfyInstaller.Plan plan = await Task.Run(() => _installer.CheckAsync(cancel.Token));
            PostPlan(plan);
            if (null != plan.Error)
            {
                _post(new { t = "comfy-install-done", ok = false, text = plan.Error });
                return;
            }

            // 진행 알림은 일하는 스레드에서 옴 → UI 줄로
            void Report(ComfyInstaller.Progress progress)
            {
                _dispatcher.BeginInvoke(() => _post(new { t = "comfy-install-progress", stage = progress.Stage, text = progress.Text, percent = progress.Percent }));
            }

            string? error = await Task.Run(() => _installer.InstallAsync(plan, Report, cancel.Token));
            if (null != error)
            {
                _post(new { t = "comfy-install-done", ok = false, text = error });
                return;
            }

            _post(new { t = "comfy-install-done", ok = true, text = "" });
            await _onInstalled(ComfyInstaller.InstallRoot,
                "설치 끝! 그림 도구를 켜는 중이에요 (처음엔 몇 분 걸릴 수 있어요). 그림 모델은 오른쪽 AI 에게 \"그림 모델 준비해 줘\" 라고 말해 주세요 — 용량·라이선스를 먼저 알려 드리고 받아 둬요.");
        }
        catch (OperationCanceledException)
        {
            _post(new { t = "comfy-install-done", ok = false, text = "취소했어요. 받다 만 파일은 지웠어요." });
        }
        catch (Exception ex)
        {
            // 예상 못한 실패도 화면이 "설치 중" 에 멈추지 않게 (반쪽 정리는 ComfyInstaller 의 finally · 다음 시도 때)
            _log("그림 도구 설치 실패: " + ex);
            _post(new { t = "comfy-install-done", ok = false, text = $"설치하지 못했어요: {ex.Message}" });
        }
        finally
        {
            _cancel = null;
            cancel.Dispose();
        }
    }

    public void Cancel()
    {
        _cancel?.Cancel();
    }

    public void Dispose()
    {
        // 설치 중 앱을 끄면 7-Zip 을 멈추고 받기를 끊음. 반쪽 폴더는 다음 [설치하기] 때 먼저 지움
        _cancel?.Cancel();
        _installer.Dispose();
    }

    private void PostPlan(ComfyInstaller.Plan plan)
    {
        _post(new
        {
            t = "comfy-plan",
            plan.Gpu,
            plan.Flavor,
            plan.IsNvidia,
            asset = plan.AssetName,
            plan.Tag,
            sizeMb = (long)Math.Round(plan.Size / (1024.0 * 1024.0)),
            freeGb = plan.FreeBytes >= 0 ? ComfyInstaller.ToGb(plan.FreeBytes) : "",
            installed = plan.AlreadyInstalled,
            folder = ComfyInstaller.InstallRoot,
            plan.Warning,
            plan.Error,
        });
    }
}
