"""Run on a dedicated test desktop with no other copy of KuroCat."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

binary = Path(sys.argv[1]).resolve()
version = sys.argv[2]
platform = sys.platform


def check(*args, code=0, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, timeout=8, **kwargs)
    if result.returncode != code:
        raise RuntimeError(f"{args}: expected {code}, got {result.returncode}: {result.stderr}")
    return result.stdout.strip()


@contextmanager
def running(*args, **kwargs):
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(args, stdout=log, stderr=log, **kwargs)
        try:
            yield process
        except Exception:
            log.seek(0)
            print(log.read().decode(errors="replace"), file=sys.stderr)
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def wait_for(probe, expected):
    for _ in range(50):
        value = probe()
        if expected(value):
            return value
        time.sleep(0.2)
    raise RuntimeError(f"Unexpected desktop state: {value!r}")


def windows_probe(pid):
    import ctypes
    from ctypes import wintypes

    user = ctypes.windll.user32
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowW.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    hwnd = user.FindWindowW("KuroCatOverlayWindowClass", None)
    owner = wintypes.DWORD()
    if hwnd and user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner)) and owner.value == pid:
        return str(hwnd) if user.IsWindowVisible(hwnd) else ""
    return ""


def linux_window(pid):
    # Only the managed X11 client is the pet. GTK also creates an unmapped
    # application leader with a similar title and the same PID.
    for line in check("wmctrl", "-lp").splitlines():
        fields = line.split(maxsplit=4)
        if len(fields) == 5 and fields[2] == str(pid) and fields[4] == "KuroCat":
            return fields[0]
    return ""


def linux_state(window):
    return check("xwininfo", "-id", window)


def full_screen_cycle(window, cli, keep_hidden):
    state = lambda: "Map State: IsViewable" in linux_state(window)
    with running("xmessage", "-title", "KuroCat fullscreen test", "Fullscreen test"):
        wid = wait_for(lambda: check("wmctrl", "-l"), lambda items: "KuroCat fullscreen test" in items)
        wid = next(line.split()[0] for line in wid.splitlines() if "KuroCat fullscreen test" in line)
        check("wmctrl", "-ia", wid)
        check("wmctrl", "-ir", wid, "-b", "add,fullscreen")
        wait_for(state, lambda visible: not visible)
        cli("hide")
        cli("show")
        if keep_hidden:
            cli("hide")
        wait_for(state, lambda visible: not visible)
    wait_for(lambda: state() == (not keep_hidden), bool)
    if keep_hidden:
        # Give the main loop a complete fullscreen poll after the window closes.
        time.sleep(0.75)
        if state():
            raise RuntimeError("Fullscreen exit restored a manually hidden pet")
        cli("show")
        wait_for(state, bool)


def run_smoke(root):
    env = dict(os.environ)
    args = []
    if platform == "darwin":
        env["HOME"] = str(root)
        args = ["-KuroCat.LastSeenChangelogVersion", version]
    elif platform == "win32":
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\KuroCat") as key:
            winreg.SetValueEx(key, "LastSeenChangelogVersion", 0, winreg.REG_SZ, version)
        args = ["--no-elevate"]
    else:
        env.update(XDG_CONFIG_HOME=str(root), XDG_RUNTIME_DIR=str(root), KUROCAT_NO_REDIRECT="1")
        config = root / "kurocat" / "config.ini"
        config.parent.mkdir()
        config.write_text(f"lastSeenChangelogVersion={version}\nautoHideFullscreen=1\n")

    def cli(*command, code=0):
        check(binary, *command, code=code, env=env)
        print(f"{' '.join(command)}: exit {code}", flush=True)

    cli("show", code=1)
    cli("hide", "extra", code=2)
    with running(binary, *args, env=env) as cat:
        if platform == "darwin":
            probe = lambda: check(sys.argv[3], str(cat.pid))
        elif platform == "win32":
            probe = lambda: windows_probe(cat.pid)
        else:
            window = wait_for(lambda: linux_window(cat.pid), bool)
            probe = lambda: window if "Map State: IsViewable" in linux_state(window) else ""

        window = wait_for(probe, bool)
        for command, expected in (("hide", ""), ("hide", ""), ("show", window), ("show", window)):
            cli(command)
            wait_for(probe, lambda actual: actual == expected)
            if cat.poll() is not None:
                raise RuntimeError(f"KuroCat exited with {cat.returncode}")
        print(f"Same GUI PID {cat.pid}, same window {window} after restore", flush=True)

        if platform.startswith("linux"):
            full_screen_cycle(window, cli, keep_hidden=False)
            full_screen_cycle(window, cli, keep_hidden=True)
            print("Fullscreen exit restores show and preserves hide", flush=True)

    cli("hide", code=1)
    if platform.startswith("linux"):
        config.write_text(f"lastSeenChangelogVersion={version}\nobsCaptureMode=1\nobsHideDesktop=1\n")
        with running(binary, env=env) as cat:
            window = wait_for(lambda: linux_window(cat.pid), bool)
            def below_desktop():
                return "_NET_WM_STATE_BELOW" in check("xprop", "-id", window, "_NET_WM_STATE")

            wait_for(below_desktop, bool)
            for command in ("hide", "show"):
                cli(command, code=3)
                if not below_desktop() or "Map State: IsViewable" not in linux_state(window):
                    raise RuntimeError("OBS window lost its mapped, below-desktop state")
            if "obsHideDesktop=1" not in config.read_text() or "obsCaptureMode=1" not in config.read_text():
                raise RuntimeError("CLI changed the OBS configuration")
            print("OBS-only retains the same mapped, below-desktop X11 window and settings", flush=True)


with tempfile.TemporaryDirectory(prefix="kurocat-visibility-") as directory:
    run_smoke(Path(directory))
