using System.Reflection;
using GameMaker.Services;

namespace GameMaker.Core;

// 설치판 종류 = 빌드 때 정해짐 (2026-11-30, 소스 하나 · 설치 파일 둘).
//   build-installer.ps1 -Edition unity → dotnet build -p:GameMakerEdition=unity → 어셈블리 메타데이터 "Edition" (GameMaker.csproj).
//   godot 판 (기본) = 지금까지의 AL-ZARD_GameMaker: 엔진 Godot·웹, Godot 동봉
//   unity 판        = AL-ZARD_GameMaker_Unity: 엔진 Unity 만, Godot 없음 (에디터는 사용자가 Unity Hub 로 설치)
// 두 판은 데이터·설정 폴더·설치 자리·업데이트 파일 이름이 따로라 한 PC 에 같이 깔려도 섞이지 않는다
public static class Edition
{
    public const string Godot = "godot";
    public const string Unity = "unity";

    public static string Current { get; } = Read();

    public static bool IsUnity => Unity == Current;

    // 창 제목·알림에 보이는 이름
    public static string AppName => IsUnity ? "AL-ZARD_GameMaker_Unity" : "AL-ZARD_GameMaker";

    // 문서\<이것> (데이터) · %LOCALAPPDATA%\<이것> (설정) · 설치 파일 이름 머리 — 설치기(.iss FolderName)와 같은 값
    public static string FolderName => IsUnity ? "AL-ZARD_GAMEMAKER_UNITY" : "AL-ZARD_GAMEMAKER";

    // build-installer.ps1 이 만드는 설치 파일 이름 (업데이트가 릴리스에서 자기 판 파일만 고르게)
    public static string SetupFileName(string version)
    {
        return $"{FolderName}-Setup-{version}.exe";
    }

    // [새 프로젝트] 에서 고를 수 있는 엔진 (앞 = 기본)
    public static IReadOnlyList<string> Engines { get; } = IsUnity
        ? new[] { Project.EngineUnity }
        : new[] { Project.EngineGodot, Project.EngineWeb };

    private static string Read()
    {
        foreach (AssemblyMetadataAttribute attribute in typeof(Edition).Assembly.GetCustomAttributes<AssemblyMetadataAttribute>())
        {
            if ("Edition" == attribute.Key && string.Equals(attribute.Value?.Trim(), Unity, StringComparison.OrdinalIgnoreCase))
            {
                return Unity;
            }
        }

        return Godot;
    }
}
