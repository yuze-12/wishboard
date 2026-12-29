# Create a desktop shortcut to the already-built WishBoard.exe
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$exe = Join-Path $Root "WishBoard.exe"
if (-not (Test-Path $exe)) {
    throw "WishBoard.exe not found. Build first: powershell -ExecutionPolicy Bypass -File scripts\build_desktop.ps1"
}
$desktop = [Environment]::GetFolderPath("Desktop")
$lnkPath = Join-Path $desktop "愿成板 WishBoard.lnk"
$shell = New-Object -ComObject WScript.Shell
$sc = $shell.CreateShortcut($lnkPath)
$sc.TargetPath = $exe
$sc.WorkingDirectory = $Root
$sc.IconLocation = "$exe,0"
$sc.Description = "愿成板 WishBoard 桌面版（独立窗口，不打开浏览器）"
$sc.Save()
Write-Host "Shortcut created: $lnkPath"