# Starts Jarvis when the PC boots. -Remove undoes it.
param([switch]$Remove)
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Jarvis.lnk'
if ($Remove) { Remove-Item $link -ErrorAction SilentlyContinue; 'Autostart removed.'; return }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$s.Arguments = '-m jarvis.app'
$s.WorkingDirectory = $PSScriptRoot
$s.Save()
"Jarvis will start at boot: $link"
