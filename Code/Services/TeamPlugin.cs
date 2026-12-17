using System.IO;
using System.Text;
using System.Text.Json;

namespace GameMaker.Services;

// 팀 플러그인 = Claude 터미널에만 붙는 Claude Code 플러그인 'gamemaker-team' (2026-12-18).
// 전에는 팀 정의(docs\agents\*.md)를 메인이 general-purpose 서브에이전트 프롬프트에 "이 파일을 읽어라"로 넘겼다 — 경로를 손으로 채워야 했고 빠뜨리기 쉬웠다.
// 이제 세션을 띄울 때마다 이 프로젝트의 팀 정의로 진짜 서브에이전트(agents/*.md, 경로 채움)와 훅(.gd 저장마다 Godot 검사)을 만들어 --plugin-dir 로 붙인다.
// 원본 = 프로젝트 팀 문서의 agents\ (앱이 켤 때마다 template 으로 덮어씀) + 설치 폴더 team_plugin\hooks\gd_check.ps1. 사용자 설정·게임 폴더는 건드리지 않는다.
public static class TeamPlugin
{
    public const string PluginName = "gamemaker-team";

    // 팀 정의 파일 → 서브에이전트 이름·설명. 표에 없는 파일(README 등)은 서브에이전트로 만들지 않는다
    private static readonly (string File, string Name, string Description, bool GodotOnly)[] Agents =
    {
        ("기획_게임디자이너.md", "game-designer", "기획팀 게임 디자이너 — 새 메커니즘·규칙·핵심 루프 설계와 기획 문서(게임컨셉·결정 기록). 재미 세 줄과 기둥 판정을 붙여 설계한다. 코드는 쓰지 않는다.", false),
        ("기획_경제디자이너.md", "economy-designer", "기획팀 경제 디자이너 — 금화·상점·확률·보상·성장 곡선. 숫자는 실력별 봇 셋 시뮬로 비교해 근거를 낸다.", false),
        ("프로그래밍_GDScript.md", "gdscript-programmer", "프로그래밍팀 — Godot 4.7.2 GDScript 구현·리팩토링·코드 리뷰. 기획 규칙을 코드로 옮기고 파싱·회귀 검사까지 돌린다.", true),
        ("QA_테스터.md", "qa-tester", "QA팀 테스터 — 변경 뒤 점검·회귀 체크리스트·버그 기록, 그리고 [▶ 플레이]를 권하기 전 재미 진단(기획 설명 없이 게임과 재미 세 줄만 보고 질타). 버그는 고치지 않고 기록한다.", false),
        ("리소스_아트.md", "art-director", "리소스팀 아트·사운드 디렉터 — 화풍 가이드, 그림·소리 요청 초안, 검수(실제 크기·실루엣·흑백), 게임 폴더로 옮기기·임포트, 손맛 연출 명세.", false),
    };

    // 만든 플러그인 폴더를 돌려준다. 팀 문서가 없거나 쓰지 못하면 null (터미널은 플러그인 없이 뜬다)
    public static string? Build(string localAppDir, string projectKey, string teamDocs, string gameDir, string godotExe, string engine)
    {
        try
        {
            string agentsSrc = Path.Combine(teamDocs, "agents");
            if (0 == teamDocs.Length || false == Directory.Exists(agentsSrc))
            {
                return null;
            }

            string dir = Path.Combine(localAppDir, "team-plugin", Sanitize(projectKey));
            if (Directory.Exists(dir))
            {
                Directory.Delete(dir, true); // 지난번 것 — 매번 새로 만드는 생성물
            }

            UTF8Encoding utf8 = new(false);
            Directory.CreateDirectory(Path.Combine(dir, ".claude-plugin"));
            Directory.CreateDirectory(Path.Combine(dir, "agents"));
            File.WriteAllText(Path.Combine(dir, ".claude-plugin", "plugin.json"), JsonSerializer.Serialize(new
            {
                name = PluginName,
                version = "1.0.0",
                description = "AL-ZARD_GameMaker 4팀(기획·프로그래밍·QA·리소스) 서브에이전트와 Godot 검사 훅. 앱이 세션을 띄울 때마다 만든다 — 고쳐도 덮인다.",
                author = new { name = "AL-ZARD_GameMaker" },
                license = "MIT",
            }, new JsonSerializerOptions { WriteIndented = true, Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping }), utf8);

            bool isGodot = Project.EngineGodot == engine;
            string godotShown = godotExe.Length > 0 ? godotExe : "(Godot 를 아직 안 받음)";
            foreach ((string file, string name, string description, bool godotOnly) in Agents)
            {
                string src = Path.Combine(agentsSrc, file);
                if (false == File.Exists(src) || (godotOnly && false == isGodot))
                {
                    continue;
                }

                string body = File.ReadAllText(src)
                    .Replace("<팀 문서 폴더>", teamDocs)
                    .Replace("<게임 폴더>", gameDir)
                    .Replace("<Godot>", godotShown);
                string head =
                    "---\n" +
                    $"name: {name}\n" +
                    $"description: {JsonSerializer.Serialize(description, new JsonSerializerOptions { Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping })}\n" +
                    "model: inherit\n" +
                    "---\n\n" +
                    $"> 이 프로젝트: 팀 문서 = `{teamDocs}` · 게임 폴더 = `{gameDir}` · Godot = `{godotShown}` (앱이 세션마다 채움)\n\n";
                File.WriteAllText(Path.Combine(dir, "agents", name + ".md"), head + body, utf8);
            }

            // Godot 검사 훅 — Godot 프로젝트이고 검사 스크립트가 설치돼 있을 때만
            string hookSrc = Path.Combine(AppContext.BaseDirectory, "team_plugin", "hooks", "gd_check.ps1");
            if (isGodot && godotExe.Length > 0 && File.Exists(hookSrc) && OperatingSystem.IsWindows())
            {
                string hooksDir = Path.Combine(dir, "hooks");
                Directory.CreateDirectory(hooksDir);
                File.Copy(hookSrc, Path.Combine(hooksDir, "gd_check.ps1"), true);
                File.WriteAllText(Path.Combine(hooksDir, "gd_check.json"), JsonSerializer.Serialize(new { godot = godotExe }), utf8);
                string command = "powershell -NoProfile -ExecutionPolicy Bypass -File \"${CLAUDE_PLUGIN_ROOT}/hooks/gd_check.ps1\"";
                File.WriteAllText(Path.Combine(hooksDir, "hooks.json"), JsonSerializer.Serialize(new
                {
                    description = "AL-ZARD_GameMaker: .gd 저장마다 Godot --check-only 검사",
                    hooks = new
                    {
                        PostToolUse = new[]
                        {
                            new { matcher = "Edit|Write|MultiEdit", hooks = new[] { new { type = "command", command, timeout = 90 } } },
                        },
                    },
                }, new JsonSerializerOptions { WriteIndented = true }), utf8);
            }

            return dir;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    private static string Sanitize(string key)
    {
        string s = new string(key.Select(c => char.IsAsciiLetterOrDigit(c) || '-' == c || '_' == c ? c : '_').ToArray());
        return 0 == s.Length ? "default" : s;
    }
}
