"""Removing Jarvis from a Windows computer.

`Jarvis.exe --remove-traces`: run by the uninstaller of the installed version, which then deletes the rest.
`Jarvis.exe --remove`: portable; asks, does the same and deletes its own folder too.
Only what belongs to this copy is touched: another Jarvis, or your own Claude Code, keeps its data.
"""
import base64
import codecs
import ctypes
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import protect, system, traces
from .i18n import t

FOLDER = Path(sys.executable).parent
# what the zip and Jarvis put there; anything else in the folder is yours and stays
OWN = ("data", "_internal", "Remove Jarvis.cmd", system.MARKER, "Jarvis.exe")
EXPLORER = r"Software\Microsoft\Windows\CurrentVersion\Explorer"
COMPATIBILITY = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store"
MUI = r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache"
TRAY = r"Control Panel\NotifyIconSettings"
JUMPLIST = r"Software\Microsoft\Windows\CurrentVersion\Search\JumplistData"
TILES = r"Software\Microsoft\Windows\CurrentVersion\Start\TileProperties"
AUDIO = r"Software\Microsoft\Internet Explorer\LowRegistry\Audio\PolicyConfig\PropertyStore"
STARTUP_NOTICE = r"Software\Microsoft\Windows\CurrentVersion\RunNotification"
PROGRAMS_ID = "{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}"  # how UserAssist writes the Start menu's folder


def ask(text: str, buttons: int = 0) -> bool:
    """A Windows message in front of everything. buttons: 0 only OK, 4 yes and no."""
    icon = 0x30 | 0x100 if buttons else 0x40  # for a question, "no" is the default
    return ctypes.windll.user32.MessageBoxW(None, text, "Jarvis", buttons | icon | 0x10000 | 0x40000) in (1, 6)


def _keys(winreg, root, path: str) -> list[str]:
    try:
        with winreg.OpenKey(root, path) as key:
            return [path + "\\" + winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


def _drop(winreg, root, path: str):
    for sub in _keys(winreg, root, path):
        _drop(winreg, root, sub)
    winreg.DeleteKey(root, path)


def device_path(folder: Path) -> str:
    r"""The folder as the volume mixer writes it, \Device\HarddiskVolume3\..., or an empty string."""
    name = ctypes.create_unicode_buffer(1024)
    found = ctypes.windll.kernel32.QueryDosDeviceW(folder.drive, name, len(name))
    return name.value + str(folder)[len(folder.drive):] if found else ""


def _shell_folder(number: int) -> Path:
    path = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, number, None, 0, path)
    return Path(path.value)


def shortcuts(folder: Path) -> tuple[set[str], list[str]]:
    """The shortcuts made by the installer, if they open this copy: their names in UserAssist and in the startup notices."""
    desktop, programs, startup = (_shell_folder(n) for n in (0x10, 0x2, 0x7))
    target, names, notices = str(folder / "Jarvis.exe"), set(), []
    for link in [desktop / "Jarvis.lnk", *programs.rglob("Jarvis.lnk")]:
        try:
            data = link.read_bytes().lower()
        except OSError:
            continue
        if not any(target.encode(e, "replace").lower() in data for e in ("utf-16-le", "mbcs")):
            continue
        names.add(str(link).lower())
        if link.is_relative_to(programs):
            names.add(f"{PROGRAMS_ID}\\{link.relative_to(programs)}".lower())
        if link.parent == startup:
            notices.append("StartupTNoti" + link.name)
    return names, notices


def registry(folder: Path) -> list[str]:
    """Delete what Windows noted for this user about the programs in the folder. Returns what is left."""
    import winreg
    root, start, left = winreg.HKEY_CURRENT_USER, str(folder).lower() + "\\", []
    links, notices = shortcuts(folder)
    values = [(COMPATIBILITY, str), (MUI, str), (JUMPLIST, str)]
    values += [(k + r"\Count", lambda n: codecs.decode(n, "rot13")) for k in _keys(winreg, root, EXPLORER + r"\UserAssist")]
    values += [(k, str) for k in _keys(winreg, root, EXPLORER + r"\FeatureUsage")]
    for path, decode in values:
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
                names = [winreg.EnumValue(key, i)[0] for i in range(winreg.QueryInfoKey(key)[1])]
                for name in names:
                    if decode(name).lower().startswith(start) or decode(name).lower() in links:
                        winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass
        except OSError:
            left.append("HKCU\\" + path)
    for path in _keys(winreg, root, TRAY):
        try:
            with winreg.OpenKey(root, path) as key:
                exe = str(winreg.QueryValueEx(key, "ExecutablePath")[0])
            if exe.lower().startswith(start):
                winreg.DeleteKey(root, path)
        except FileNotFoundError:
            pass
        except OSError:
            left.append("HKCU\\" + path)
    for name in notices:
        try:
            with winreg.OpenKey(root, STARTUP_NOTICE, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass
        except OSError:
            left.append("HKCU\\" + STARTUP_NOTICE)
    device = device_path(folder).lower()
    for path in _keys(winreg, root, AUDIO) if device else []:
        try:
            with winreg.OpenKey(root, path) as key:
                app = str(winreg.QueryValueEx(key, "")[0]).lower()
            if f"|{device}\\" in app:
                _drop(winreg, root, path)
        except FileNotFoundError:
            pass
        except OSError:
            left.append("HKCU\\" + path)
    path = f"{TILES}\\W~{folder}"  # one key inside the other, as the folders are
    try:
        winreg.OpenKey(root, path).Close()
        _drop(winreg, root, path)
        while (path := path.rpartition("\\")[0]) != TILES:
            with winreg.OpenKey(root, path) as key:
                if any(winreg.QueryInfoKey(key)[:2]):  # it is also about something else
                    break
            winreg.DeleteKey(root, path)
    except FileNotFoundError:
        pass
    except OSError:
        left.append("HKCU\\" + path)
    return left


def crash_reports() -> list[str]:
    base, left = Path(os.environ["LOCALAPPDATA"]), []
    found = list((base / "CrashDumps").glob("Jarvis.exe.*.dmp"))
    found += (base / "Microsoft" / "Windows" / "WER").glob("Report*/*_Jarvis.exe_*")
    for path in found:
        shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)
        if path.exists():
            left.append(str(path))
    return left


def everything() -> list[str]:
    """All that is outside the folder. Returns what could not be deleted."""
    left = []
    for step in (traces.clean, lambda: registry(FOLDER), crash_reports):
        try:
            left += step() or []
        except Exception as e:  # one failure must not stop the others
            left.append(str(e))
    return left


def prefetch() -> bool:
    """The list of files Windows loads with Jarvis.exe. Needs an administrator: Windows asks."""
    command = '/c del /q "%SystemRoot%\\Prefetch\\JARVIS.EXE-*.pf"'
    cmd = str(Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe")
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", cmd, command, None, 0) > 32


def sign_out():
    """Of Jarvis only: the environment keeps Claude Code away from the user's own sign-in."""
    cli = system.claude_cli()
    if cli and protect.SIGN_IN.is_file():
        try:
            subprocess.run([cli, "auth", "logout"], capture_output=True, timeout=30, creationflags=system.NO_WINDOW,
                           env=os.environ | system.claude_env())
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f"Sign-out failed: {e}", file=sys.stderr)


def delete_folder(folder: Path, pid: int) -> subprocess.Popen:
    """A program cannot delete itself: PowerShell does it once Jarvis has closed. It clears the registry again too,
    because Windows notes the program once more when its last window closes."""
    if not (folder / system.MARKER).is_file():
        raise OSError(f"{folder} is not a portable Jarvis")
    # paths travel in the environment, so no character in them can become a command.
    # .NET's Delete removes links without following them
    script = r"""
function Clear-Notes {
  $user = [Microsoft.Win32.Registry]::CurrentUser
  $start = $env:JARVIS_FOLDER + '\'
  $explorer, $tray, $tiles, $audio, $plain = $env:JARVIS_KEYS -split '\|'
  $lists = @($plain | ForEach-Object { ,@($_, $false) })
  foreach ($group in @('UserAssist', '\Count', $true), @('FeatureUsage', '', $false)) {
    $key = $user.OpenSubKey("$explorer\$($group[0])")
    if ($key) { $lists += @($key.GetSubKeyNames() | ForEach-Object { ,@("$explorer\$($group[0])\$_$($group[1])", $group[2]) }); $key.Close() }
  }
  foreach ($list in $lists) {
    try {
      $key = $user.OpenSubKey($list[0], $true)
      if (-not $key) { continue }
      foreach ($name in $key.GetValueNames()) {
        $path = $name
        if ($list[1]) {  # ROT13
          $path = [regex]::Replace($name, '[A-Za-z]', { param($m) $c = [int][char]$m.Value; $a = if ($c -ge 97) { 97 } else { 65 }; [string][char](($c - $a + 13) % 26 + $a) })
        }
        if ($path.StartsWith($start, 'OrdinalIgnoreCase')) { $key.DeleteValue($name) }
      }
      $key.Close()
    } catch {}
  }
  $key = $user.OpenSubKey($tray, $true)
  if ($key) {
    foreach ($name in $key.GetSubKeyNames()) {
      try {
        $item = $key.OpenSubKey($name); $path = [string]$item.GetValue('ExecutablePath'); $item.Close()
        if ($path.StartsWith($start, 'OrdinalIgnoreCase')) { $key.DeleteSubKeyTree($name) }
      } catch {}
    }
    $key.Close()
  }
  $key = $user.OpenSubKey($audio, $true)
  if ($key -and $env:JARVIS_DEVICE) {
    foreach ($name in $key.GetSubKeyNames()) {
      try {
        $item = $key.OpenSubKey($name); $app = [string]$item.GetValue(''); $item.Close()
        if ($app.IndexOf('|' + $env:JARVIS_DEVICE + '\', [StringComparison]::OrdinalIgnoreCase) -ge 0) { $key.DeleteSubKeyTree($name) }
      } catch {}
    }
    $key.Close()
  }
  try {
    $path = "$tiles\W~$env:JARVIS_FOLDER"
    $user.DeleteSubKeyTree($path)
    while (($path = $path.Substring(0, $path.LastIndexOf('\'))) -ne $tiles) {
      $key = $user.OpenSubKey($path); $used = $key.SubKeyCount + $key.ValueCount; $key.Close()
      if ($used) { break }
      $user.DeleteSubKey($path)
    }
  } catch {}
}
try { Wait-Process -Id $env:JARVIS_PID -Timeout 60 -ErrorAction Stop } catch {}
$own = $env:JARVIS_OWN -split '\|' | ForEach-Object { [IO.Path]::Combine($env:JARVIS_FOLDER, $_) }
for ($i = 0; $i -lt 20; $i++) {
  foreach ($p in $own) {
    try { if ([IO.Directory]::Exists($p)) { [IO.Directory]::Delete($p, $true) } else { [IO.File]::Delete($p) } } catch {}
  }
  if (-not ($own | Where-Object { [IO.File]::Exists($_) -or [IO.Directory]::Exists($_) })) { break }
  Start-Sleep -Milliseconds 500
}
try { [IO.Directory]::Delete($env:JARVIS_FOLDER) } catch {}
Start-Sleep -Seconds 2
Clear-Notes
if ($own | Where-Object { [IO.File]::Exists($_) -or [IO.Directory]::Exists($_) }) { Start-Process explorer.exe -ArgumentList ('"' + $env:JARVIS_FOLDER + '"') }
"""
    windows = os.environ["SystemRoot"]
    return subprocess.Popen(
        [str(Path(windows) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"), "-NoProfile",
         "-NonInteractive", "-EncodedCommand", base64.b64encode(script.encode("utf-16-le")).decode()],
        cwd=windows, creationflags=system.NO_WINDOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=os.environ | {"JARVIS_PID": str(pid), "JARVIS_FOLDER": str(folder), "JARVIS_OWN": "|".join(OWN),
                          "JARVIS_DEVICE": device_path(folder),
                          "JARVIS_KEYS": "|".join((EXPLORER, TRAY, TILES, AUDIO, COMPATIBILITY, MUI, JUMPLIST))})


def confirm() -> bool:
    return ask(t("rm_confirm", folder=str(FOLDER)), 4)


def start():
    """From the settings, already confirmed: go on in a new process while this one closes."""
    subprocess.Popen([sys.executable, "--remove", "--confirmed"], env=os.environ | {"PYINSTALLER_RESET_ENVIRONMENT": "1"})


def _wait_until_closed(seconds: float) -> bool:
    end = time.monotonic() + seconds
    while system.is_running():
        if time.monotonic() > end:
            return False
        time.sleep(0.3)
    return True


def portable(confirmed: bool):
    if not confirmed and not confirm():
        return
    if not _wait_until_closed(30 if confirmed else 0) or not system.single_instance():
        ask(t("rm_running"))
        return
    protect.unlock()
    sign_out()
    left = everything()
    if ask(t("rm_prefetch"), 4) and not prefetch():
        left.append(r"C:\Windows\Prefetch\JARVIS.EXE-*.pf")
    ask(t("rm_done") + ("\n\n" + t("rm_left") + "\n" + "\n".join(left) if left else ""))
    delete_folder(FOLDER, os.getpid())


def saved_key():
    """keyring keeps a second copy (anthropic_api_key@jarvis) of a key saved twice: it knows how to delete both."""
    import keyring
    from keyring.errors import PasswordDeleteError
    try:
        keyring.delete_password("jarvis", "anthropic_api_key")
    except PasswordDeleteError:  # none saved
        pass


def installed():
    """Silent, for the uninstaller, which then deletes settings, chats and sign-in with Jarvis's data folder."""
    try:
        protect.unlock()
        sign_out()
    except Exception as e:  # the files go away in any case
        print(f"Sign-out failed: {e}", file=sys.stderr)
    for problem in everything():
        print(f"Not deleted: {problem}", file=sys.stderr)
    try:
        saved_key()
    except Exception as e:
        print(f"API key not deleted: {e}", file=sys.stderr)
