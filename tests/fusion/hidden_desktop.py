"""Start a process on a desktop of its own, so its windows never show on the artist's screen.

Fusion Studio has no windowless mode: `Fusion.exe comp -render` opens its main window and takes the
focus, and it ignores a minimised start (STARTUPINFO's SW_SHOWMINNOACTIVE, Qt shows the window itself).
A second desktop in the same window station (CreateDesktop) keeps the GPU and the session, and nothing
drawn there reaches the screen or the keyboard. Windows only; elsewhere use subprocess as usual.
"""

import ctypes
import subprocess
from ctypes import wintypes

DESKTOP_NAME = "MonoFXTestRender"
_GENERIC_ALL = 0x10000000
_WAIT_TIMEOUT = 0x00000102

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE),
    ]


class _ProcessInfo(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


_user32.CreateDesktopW.restype = wintypes.HANDLE
_user32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD,
                                   wintypes.DWORD, ctypes.c_void_p]
_kernel32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                     wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                                     ctypes.POINTER(_StartupInfo), ctypes.POINTER(_ProcessInfo)]
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

_desktop = None  # kept open for the life of this Python process: a desktop goes when its last handle does


def _ensure_desktop():
    global _desktop
    if _desktop is None:
        _desktop = _user32.CreateDesktopW(DESKTOP_NAME, None, None, 0, _GENERIC_ALL, None)
        if not _desktop:
            raise ctypes.WinError(ctypes.get_last_error())
    return DESKTOP_NAME


class HiddenProcess:
    """The part of subprocess.Popen render() uses: poll(), kill(), wait(), returncode, pid."""

    def __init__(self, args):
        si = _StartupInfo()
        si.cb = ctypes.sizeof(si)
        si.lpDesktop = _ensure_desktop()
        pi = _ProcessInfo()
        cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(a) for a in args]))
        if not _kernel32.CreateProcessW(None, cmdline, None, None, False, 0, None, None,
                                        ctypes.byref(si), ctypes.byref(pi)):
            raise ctypes.WinError(ctypes.get_last_error())
        _kernel32.CloseHandle(pi.hThread)
        self._handle, self.pid, self.returncode = pi.hProcess, pi.dwProcessId, None

    def poll(self):
        if self.returncode is None and _kernel32.WaitForSingleObject(self._handle, 0) != _WAIT_TIMEOUT:
            code = wintypes.DWORD()
            _kernel32.GetExitCodeProcess(self._handle, ctypes.byref(code))
            self.returncode = code.value
        return self.returncode

    def wait(self, timeout=None):
        ms = 0xFFFFFFFF if timeout is None else int(timeout * 1000)
        if _kernel32.WaitForSingleObject(self._handle, ms) == _WAIT_TIMEOUT:
            raise subprocess.TimeoutExpired(str(self.pid), timeout)
        return self.poll()

    def kill(self):
        if self.poll() is None:
            _kernel32.TerminateProcess(self._handle, 1)

    def __del__(self):
        if getattr(self, "_handle", None):
            _kernel32.CloseHandle(self._handle)
            self._handle = None
