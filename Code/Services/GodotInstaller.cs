using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Security.Cryptography;

namespace GameMaker.Services;

// 게임 엔진 Godot 4.7.2 받기 — 게임 칸 [Godot 받기] (2026-12-07, 설치기에서 앱으로 옮김).
// 그 전(1.5.0 까지)은 설치기가 Installer\godot-setup.ps1 로 받았음 — 같은 주소·같은 SHA512·같은 자리라 그때 받은 것도 그대로 씀.
// 자리 = <설치 폴더>\godot (AppConfig.ResolveGodotExe 가 찾는 곳. 새 버전 설치 땐 그대로, 제거 땐 같이 지움 — Installer\AL-ZARD_GAMEMAKER.iss [UninstallDelete])
// 순서: godot.download 에 zip 받기(SHA512 대조) → godot.partial 에 풀기 → Godot_v4.7.2-stable_win64*.exe 를 godot 폴더로 → 반쪽 정리
// Godot 판을 바꿀 땐 Url·Sha512(godot-builds 릴리스의 SHA512-SUMS.txt)·ExeName · Code/template/참고/godot/VERSION.md 를 같이
public sealed class GodotInstaller : IDisposable
{
    public const string FolderName = "godot";
    public const string Version = "4.7.2";
    private const string Url = "https://github.com/godotengine/godot-builds/releases/download/4.7.2-stable/Godot_v4.7.2-stable_win64.exe.zip";
    private const string Sha512 = "83decd58fdf67b9d657958a1ae6bf1929c20785315a81effe245874cdc57acb709bf868e00778a96984338c1b29dafdb453c6847747694621c6ecf5da2259993";
    private const string ExeName = "Godot_v4.7.2-stable_win64.exe";
    private const string ExePattern = "Godot_v4.7.2-stable_win64*.exe"; // 본판 + 콘솔판(_console)
    private const string UserAgent = "AL-ZARD_GameMaker";

    private readonly HttpClient _http = new() { Timeout = Timeout.InfiniteTimeSpan };
    private int _busy; // 0 = 쉼, 1 = 받는 중

    public GodotInstaller()
    {
        _http.DefaultRequestHeaders.UserAgent.ParseAdd(UserAgent);
    }

    public static string InstallRoot => Path.Combine(AppContext.BaseDirectory, FolderName);
    private static string PartialDir => Path.Combine(AppContext.BaseDirectory, FolderName + ".partial");
    private static string DownloadDir => Path.Combine(AppContext.BaseDirectory, FolderName + ".download");

    public bool IsBusy => 1 == Volatile.Read(ref _busy);

    // 성공 = null, 실패 = 이유 (친구가 읽는 말). 취소 = OperationCanceledException. 끝나면(성공·실패·취소) 반쪽 폴더를 지움
    public async Task<string?> InstallAsync(Action<string, double> report, CancellationToken cancel)
    {
        if (false == OperatingSystem.IsWindows())
        {
            return "자동 받기는 Windows 에서만 돼요.";
        }

        if (0 != Interlocked.Exchange(ref _busy, 1))
        {
            return "이미 받는 중이에요.";
        }

        try
        {
            if (File.Exists(Path.Combine(InstallRoot, ExeName)))
            {
                return null;
            }

            DeleteDir(PartialDir);
            DeleteDir(DownloadDir);
            Directory.CreateDirectory(DownloadDir);
            string zip = Path.Combine(DownloadDir, "godot.zip");
            await Downloader.DownloadAsync(_http, Url, zip, 0, HashAlgorithmName.SHA512, Sha512, $"Godot {Version} 받는 중", report, cancel);

            report("압축 푸는 중…", -1);
            await Task.Run(() => ZipFile.ExtractToDirectory(zip, PartialDir, overwriteFiles: true), cancel);
            string[] exes = Directory.GetFiles(PartialDir, ExePattern, SearchOption.AllDirectories);
            if (false == exes.Any(exe => string.Equals(Path.GetFileName(exe), ExeName, StringComparison.OrdinalIgnoreCase)))
            {
                return $"받은 압축 안에 {ExeName} 이 없어요. Godot 배포 모양이 바뀌었을 수 있어요.";
            }

            // godot 폴더에 다른 파일이 있어도 지우지 않고 실행 파일만 넣음
            Directory.CreateDirectory(InstallRoot);
            foreach (string exe in exes)
            {
                File.Copy(exe, Path.Combine(InstallRoot, Path.GetFileName(exe)), overwrite: true);
            }

            return null;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or HttpRequestException or InvalidDataException)
        {
            return $"Godot 를 받지 못했어요: {ex.Message}";
        }
        finally
        {
            DeleteDir(PartialDir);
            DeleteDir(DownloadDir);
            Volatile.Write(ref _busy, 0);
        }
    }

    private static void DeleteDir(string dir)
    {
        try
        {
            if (Directory.Exists(dir))
            {
                Directory.Delete(dir, recursive: true);
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            // 다음 받기 때 다시
        }
    }

    public void Dispose()
    {
        _http.Dispose();
    }
}
