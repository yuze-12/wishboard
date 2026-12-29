# Build Ready-to-run WishBoard.exe (native WebView2 desktop window, no browser)
param(
    [string]$Python = "E:\python\python.exe"
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

if (-not (Test-Path $Python)) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $cmd) { throw "python not found; pass -Python <path-to-python.exe>" }
    $Python = $cmd.Source
}

& $Python -c "import webview, PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Missing build dependencies. Run: $Python -m pip install -r requirements-desktop.txt"
}

$icon = Join-Path $Root "web\assets\wishboard.ico"
$entry = Join-Path $Root "web\wishboard_app.py"
$dist = Join-Path $Root "dist"
$work = Join-Path $Root "build\pyinstaller"
$spec = Join-Path $Root "build"

& $Python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name WishBoard `
    --icon $icon `
    --distpath $dist `
    --workpath $work `
    --specpath $spec `
    --collect-all webview `
    --collect-all clr_loader `
    --collect-all pythonnet `
    $entry
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

$built = Join-Path $dist "WishBoard.exe"
if (-not (Test-Path $built)) { throw "Build output not found: $built" }
Copy-Item $built (Join-Path $Root "WishBoard.exe") -Force
Write-Host "Built: $built"
Write-Host "Copied: $(Join-Path $Root 'WishBoard.exe')"
