# gd_check.ps1 — GameMaker 팀 플러그인 훅 (PostToolUse: Edit|Write|MultiEdit).
# 방금 고친 파일이 Godot 프로젝트의 .gd 면 Godot 콘솔판 --check-only 로 문법·타입 검사를 돌리고,
# 오류가 있으면 stderr 로 돌려주며 exit 2 → Claude 가 바로 보고 고친다. 오류가 없거나 .gd 가 아니면 조용히 exit 0.
# Godot 경로 = 같은 폴더 gd_check.json 의 "godot" (앱이 세션을 띄울 때마다 씀 — Services/TeamPlugin.cs).
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
# Claude Code 는 stdin 을 UTF-8 로 준다 — 콘솔 기본(한국어 Windows = 949)으로 읽으면 한글 경로가 깨진다
$stdin = New-Object IO.StreamReader([Console]::OpenStandardInput(), (New-Object Text.UTF8Encoding $false))
$raw = $stdin.ReadToEnd()
try { $payload = $raw | ConvertFrom-Json } catch { exit 0 }
$file = $payload.tool_input.file_path
if (-not $file -or -not $file.ToLower().EndsWith('.gd')) { exit 0 }
if (-not (Test-Path -LiteralPath $file)) { exit 0 }

$cfgPath = Join-Path $PSScriptRoot 'gd_check.json'
if (-not (Test-Path -LiteralPath $cfgPath)) { exit 0 }
$godot = (Get-Content -LiteralPath $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json).godot
if (-not $godot) { exit 0 }
# 콘솔판이 있으면 그쪽 (창 없이 출력이 나온다)
$console = $godot -replace '\.exe$', '_console.exe'
if (-not $godot.EndsWith('_console.exe') -and (Test-Path -LiteralPath $console)) { $godot = $console }
if (-not (Test-Path -LiteralPath $godot)) { exit 0 }

# project.godot 이 있는 폴더까지 위로
$dir = Split-Path -Parent (Resolve-Path -LiteralPath $file).Path
$root = $null
while ($dir) {
    if (Test-Path -LiteralPath (Join-Path $dir 'project.godot')) { $root = $dir; break }
    $parent = Split-Path -Parent $dir
    if ($parent -eq $dir) { break }
    $dir = $parent
}
if (-not $root) { exit 0 }
$full = (Resolve-Path -LiteralPath $file).Path
$rel = 'res://' + $full.Substring($root.Length).TrimStart('\', '/').Replace('\', '/')

# 처음 보는 class_name 이 있으면 전역 클래스 목록이 낡았을 수 있어 가져오기를 먼저 한 번 (짧음)
$cache = Join-Path $root '.godot\global_script_class_cache.cfg'
$text = Get-Content -LiteralPath $full -Raw -Encoding UTF8
if ($text -match '(?m)^class_name\s+(\w+)') {
    $cls = $Matches[1]
    if (-not (Test-Path -LiteralPath $cache) -or -not (Select-String -LiteralPath $cache -SimpleMatch "&`"$cls`"" -Quiet)) {
        & $godot --headless --path $root --import *> $null
    }
}

# SilentlyContinue 면 PowerShell 5.1 이 Godot 의 stderr(오류 줄)를 삼킨다 — 이 줄만 Continue
$ErrorActionPreference = 'Continue'
$out = @(& $godot --headless --path $root --check-only --script $rel 2>&1 | ForEach-Object { "$_" })
$ErrorActionPreference = 'SilentlyContinue'

# --check-only --script 에선 자동 로드(project.godot [autoload])가 안 올라와 "Identifier not found: Juice" 같은 가짜 오류가 난다 (12/18 실측).
# 그 오류면: class_name 줄을 비우고 끝에 자동 로드 이름을 var 로 선언한 임시 사본을 같은 프로젝트 .godot\ 에 써서 다시 검사 — 끝에 붙여 줄 번호는 그대로, 뒤에 숨은 진짜 오류도 보인다.
$autoloads = @()
$inAuto = $false
foreach ($pl in (Get-Content -LiteralPath (Join-Path $root 'project.godot') -Encoding UTF8)) {
    if ($pl -match '^\s*\[(.+)\]\s*$') { $inAuto = ($Matches[1] -eq 'autoload'); continue }
    if ($inAuto -and $pl -match '^\s*(\w+)\s*=') { $autoloads += $Matches[1] }
}
$firstMissing = ($out | Where-Object { $_ -match 'Identifier not found: (\w+)' } | Select-Object -First 1)
if ($autoloads.Count -gt 0 -and $firstMissing -and $firstMissing -match 'Identifier not found: (\w+)' -and $autoloads -contains $Matches[1]) {
    $tmpName = 'gd_check_tmp.gd'
    $tmp = Join-Path $root ".godot\$tmpName"
    $body = [regex]::Replace($text, '(?m)^class_name\s+\w+.*$', '')
    $decl = ($autoloads | ForEach-Object { "var $_" }) -join "`n"
    [IO.File]::WriteAllText($tmp, $body.TrimEnd() + "`n`n" + $decl + "`n", (New-Object Text.UTF8Encoding $false))
    $ErrorActionPreference = 'Continue'
    $out = @(& $godot --headless --path $root --check-only --script "res://.godot/$tmpName" 2>&1 | ForEach-Object { "$_".Replace("res://.godot/$tmpName", $rel) })
    $ErrorActionPreference = 'SilentlyContinue'
    Remove-Item -LiteralPath $tmp -Force
}

$errors = New-Object System.Collections.Generic.List[string]
for ($i = 0; $i -lt $out.Count; $i++) {
    $line = $out[$i]
    if ($line -match 'SCRIPT ERROR|Parse Error|Compile Error|Failed to load script') {
        $errors.Add($line.Trim())
        if ($i + 1 -lt $out.Count -and $out[$i + 1] -match '^\s+at: ') { $errors.Add('   ' + $out[$i + 1].Trim()); $i++ }
    }
}
if ($errors.Count -eq 0) { exit 0 }
[Console]::Error.WriteLine("Godot 검사 실패 ($rel) — 고친 뒤 다시 저장하면 훅이 다시 검사한다:")
foreach ($e in ($errors | Select-Object -First 12)) { [Console]::Error.WriteLine($e) }
exit 2
