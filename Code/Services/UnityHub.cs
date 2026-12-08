using System.Diagnostics;
using System.IO;

namespace GameMaker.Services;

// Unity Hub 찾기·깔기·열기 — 게임 칸 [Unity Hub 설치]·[Unity Hub 열기] (2026-12-07).
// 앱은 Unity 에디터를 대신 깔 수 없음 (재배포 불가 · Personal 은 Hub 로그인으로만 활성화) → Hub 까지만 깔아 주고, 로그인·Unity 6 설치는 Hub 화면에서 사용자가.
// 깔기 = winget (Windows 10 1809+ 기본 앱 설치기, 패키지 Unity.UnityHub — 2026-12-07 winget show 로 확인) 을 보이는 창으로. winget 이 없으면 공식 내려받기 페이지를 엶
public static class UnityHub
{
    public const string DownloadPage = "https://unity.com/download";
    private const string WingetId = "Unity.UnityHub";

    // Hub 실행 파일. 기본 = %ProgramFiles%\Unity Hub, 사용자 설치 = %LOCALAPPDATA%\Programs\Unity Hub. 없으면 ""
    public static string FindExe()
    {
        if (false == OperatingSystem.IsWindows())
        {
            // 맥 (1.8.0): 앱 묶음 폴더 자체 — Open 이 UseShellExecute(= macOS open)로 띄움
            string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            string[] apps = { "/Applications/Unity Hub.app", Path.Combine(home, "Applications", "Unity Hub.app") };
            return apps.FirstOrDefault(Directory.Exists) ?? "";
        }

        string[] candidates =
        {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Unity Hub", "Unity Hub.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Unity Hub", "Unity Hub.exe"),
        };
        return candidates.FirstOrDefault(File.Exists) ?? "";
    }

    // winget 으로 깔기 시작 (창이 떠서 진행이 보이고, 관리자 확인창이 뜰 수 있음). 시작한 프로세스, winget 이 없으면 null
    public static Process? StartInstall()
    {
        if (false == OperatingSystem.IsWindows() || 0 == FindWinget().Length)
        {
            return null;
        }

        // cmd 창 하나에서 winget → 끝나면 5초 보여 주고 닫힘
        ProcessStartInfo info = new(Path.Combine(Environment.SystemDirectory, "cmd.exe"))
        {
            Arguments = $"/c winget install --id {WingetId} -e --accept-package-agreements --accept-source-agreements & timeout /t 5",
            UseShellExecute = true,
        };
        return Process.Start(info);
    }

    public static void Open(string hubExe)
    {
        Process.Start(new ProcessStartInfo(hubExe) { UseShellExecute = true });
    }

    // winget = 앱 실행 별칭 %LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe (PATH 에도 그 폴더가 있음)
    private static string FindWinget()
    {
        string alias = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Microsoft", "WindowsApps", "winget.exe");
        if (File.Exists(alias))
        {
            return alias;
        }

        foreach (string dir in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            string candidate = Path.Combine(dir.Trim(), "winget.exe");
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        return "";
    }
}
