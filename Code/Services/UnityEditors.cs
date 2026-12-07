using System.IO;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace GameMaker.Services;

// Unity 프로젝트: 깔린 Unity 에디터 찾기 (2026-11-30, 12/07 판 합침 뒤로는 엔진 셋 중 하나). 앱이 에디터를 싣지 않는다 — Unity 라이선스상 재배포 불가, 사용자가 Unity Hub 로 깔고 로그인.
// 찾는 순서: 설정 UnityExe → Unity Hub 자리들의 <판>\Editor\Unity.exe 중 (프로젝트가 정한 판 = ProjectSettings\ProjectVersion.txt 가 있으면 그 판, 없으면 가장 높은 판)
//   Hub 자리 = %ProgramFiles%\Unity\Hub\Editor (기본) · %APPDATA%\UnityHub\secondaryInstallPath.json (Hub 설정에서 바꾼 설치 자리, JSON 문자열 하나)
//              · %APPDATA%\UnityHub\editors*.json 안의 Unity.exe 경로 (Hub 에 "찾아서 추가" 한 에디터 — 형식이 판마다 달라 문자열만 훑음)
public static class UnityEditors
{
    public sealed record Editor(string Exe, string Version);

    private static readonly Regex ProjectVersionPattern = new(@"^m_EditorVersion:\s*(\S+)", RegexOptions.Multiline);

    // projectDir = 게임 폴더 (없거나 아직 유니티로 안 열었으면 ""/판 없음 → 가장 높은 판). 못 찾으면 null
    public static Editor? Find(string configuredExe, string projectDir)
    {
        if (configuredExe.Length > 0)
        {
            return new Editor(configuredExe, "");
        }

        List<Editor> installed = Installed();
        if (0 == installed.Count)
        {
            return null;
        }

        string wanted = ProjectVersion(projectDir);
        Editor? exact = installed.FirstOrDefault(item => string.Equals(item.Version, wanted, StringComparison.OrdinalIgnoreCase));
        // 프로젝트 판이 없으면: Unity 6(6000.*) 정식판(f) 먼저 → 그다음 높은 판 (알파·베타·2022 가 먼저 뽑히지 않게)
        return exact ?? installed
            .OrderByDescending(item => item.Version.StartsWith("6", StringComparison.Ordinal) && item.Version.Length >= 4 && char.IsDigit(item.Version[3]))
            .ThenByDescending(item => IsFinalRelease(item.Version))
            .ThenByDescending(item => SortKey(item.Version))
            .First();
    }

    // "6000.0.23f1" = 정식판, "6000.1.0b2"·"a"·"p" 는 아님
    private static bool IsFinalRelease(string version)
    {
        return Regex.IsMatch(version, @"^\d+\.\d+\.\d+f\d+$");
    }

    // 게임 폴더의 ProjectSettings\ProjectVersion.txt 가 적은 판 (유니티로 한 번 열면 생김). 없으면 ""
    public static string ProjectVersion(string projectDir)
    {
        try
        {
            string path = Path.Combine(projectDir, "ProjectSettings", "ProjectVersion.txt");
            if (projectDir.Length > 0 && File.Exists(path))
            {
                Match match = ProjectVersionPattern.Match(File.ReadAllText(path));
                return match.Success ? match.Groups[1].Value.Trim() : "";
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            // 유니티가 쓰는 중 — 판 모름으로
        }

        return "";
    }

    // 깔린 에디터 전부 (같은 exe 는 한 번)
    public static List<Editor> Installed()
    {
        Dictionary<string, Editor> found = new(StringComparer.OrdinalIgnoreCase);
        foreach (string root in HubRoots())
        {
            try
            {
                if (false == Directory.Exists(root))
                {
                    continue;
                }

                foreach (string versionDir in Directory.GetDirectories(root))
                {
                    string exe = EditorExe(versionDir);
                    if (File.Exists(exe))
                    {
                        found.TryAdd(Path.GetFullPath(exe), new Editor(Path.GetFullPath(exe), Path.GetFileName(versionDir)));
                    }
                }
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                // 못 읽는 자리는 건너뜀
            }
        }

        foreach (string exe in LocatedByHub())
        {
            if (File.Exists(exe))
            {
                // <판>\Editor\Unity.exe 모양이면 판 = 그 위 폴더 이름
                string version = Path.GetFileName(Path.GetDirectoryName(Path.GetDirectoryName(exe)) ?? "") ?? "";
                found.TryAdd(Path.GetFullPath(exe), new Editor(Path.GetFullPath(exe), version));
            }
        }

        return found.Values.ToList();
    }

    private static string EditorExe(string versionDir)
    {
        return OperatingSystem.IsWindows()
            ? Path.Combine(versionDir, "Editor", "Unity.exe")
            : Path.Combine(versionDir, "Unity.app", "Contents", "MacOS", "Unity");
    }

    private static IEnumerable<string> HubRoots()
    {
        if (OperatingSystem.IsWindows())
        {
            yield return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Unity", "Hub", "Editor");
        }
        else
        {
            yield return "/Applications/Unity/Hub/Editor";
        }

        string secondary = HubConfigPath("secondaryInstallPath.json");
        string? custom = null;
        try
        {
            if (File.Exists(secondary))
            {
                using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(secondary));
                if (JsonValueKind.String == doc.RootElement.ValueKind)
                {
                    custom = doc.RootElement.GetString();
                }
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            // 깨졌거나 못 읽음 — 기본 자리만
        }

        if (false == string.IsNullOrWhiteSpace(custom))
        {
            yield return custom.Trim();
        }
    }

    // Hub 가 기억하는 에디터 경로 (editors.json · editors-v2.json 등) — 형식을 가정하지 않고 Unity 실행 파일로 끝나는 문자열만 모음
    private static IEnumerable<string> LocatedByHub()
    {
        string dir = Path.GetDirectoryName(HubConfigPath("x")) ?? "";
        List<string> paths = new();
        try
        {
            if (false == Directory.Exists(dir))
            {
                return paths;
            }

            foreach (string file in Directory.GetFiles(dir, "editors*.json"))
            {
                using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(file));
                CollectExePaths(doc.RootElement, paths);
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            // 못 읽으면 기본 자리만
        }

        return paths;
    }

    private static void CollectExePaths(JsonElement element, List<string> paths)
    {
        switch (element.ValueKind)
        {
            case JsonValueKind.Object:
                foreach (JsonProperty property in element.EnumerateObject())
                {
                    CollectExePaths(property.Value, paths);
                }

                break;
            case JsonValueKind.Array:
                foreach (JsonElement item in element.EnumerateArray())
                {
                    CollectExePaths(item, paths);
                }

                break;
            case JsonValueKind.String:
                string value = element.GetString() ?? "";
                string tail = OperatingSystem.IsWindows() ? "Unity.exe" : "Unity";
                if (value.EndsWith(tail, StringComparison.OrdinalIgnoreCase) && Path.IsPathRooted(value))
                {
                    paths.Add(value);
                }

                break;
        }
    }

    private static string HubConfigPath(string name)
    {
        string appData = OperatingSystem.IsWindows()
            ? Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData)
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Library", "Application Support");
        return Path.Combine(appData, "UnityHub", name);
    }

    // "6000.0.23f1" → (6000, 0, 23, 1) 순서 비교용. 숫자가 아닌 자리는 나눔표
    private static string SortKey(string version)
    {
        IEnumerable<string> numbers = Regex.Matches(version, @"\d+").Select(match => match.Value.PadLeft(8, '0'));
        return string.Join('.', numbers);
    }
}
