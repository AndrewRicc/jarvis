# Fa partire Jarvis all'accensione del PC. Con -Rimuovi lo toglie.
param([switch]$Rimuovi)
$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'Jarvis.lnk'
if ($Rimuovi) { Remove-Item $link -ErrorAction SilentlyContinue; 'Avvio automatico rimosso.'; return }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$s.Arguments = '-m jarvis.app'
$s.WorkingDirectory = $PSScriptRoot
$s.Save()
"Jarvis partirà all'accensione: $link"
