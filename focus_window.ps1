$ErrorActionPreference = 'Stop'
$exe = Join-Path $PSScriptRoot 'FocusStudio\FocusStudio.exe'
$process = Get-Process -Name 'FocusStudio' -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $process) {
    if (-not (Test-Path -LiteralPath $exe)) { exit 0 }
    $process = Start-Process -FilePath $exe -PassThru
}

Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class FocusWindow {
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr hWnd, int x, int y, int width, int height, bool repaint);
}
'@

for ($i = 0; $i -lt 30; $i++) {
    $process.Refresh()
    if ($process.MainWindowHandle -ne 0) { break }
    Start-Sleep -Milliseconds 500
}
if ($process.MainWindowHandle -eq 0) { exit 0 }

Add-Type -AssemblyName System.Windows.Forms
$area = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$width, $height, $margin = 520, 390, 16
$x = $area.Right - $width - $margin
$y = $area.Bottom - $height - $margin
[FocusWindow]::ShowWindowAsync($process.MainWindowHandle, 9) | Out-Null
[FocusWindow]::MoveWindow($process.MainWindowHandle, $x, $y, $width, $height, $true) | Out-Null
