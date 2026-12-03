"""Operating-system glue for running next to DJ software on one machine.

On Linux the compositor places and fullscreens the window (see the README's
Hyprland rule) and nothing here is needed. Windows needs three things before
the first window exists:

* DPI awareness. Without it, Windows at 125 % scaling lies to SDL about
  every size and position and then stretches the window bitmap, so the
  projector gets a blurry 1536x864 view of a 1920x1080 screen.
* Below-normal process priority. The DJ software's audio thread must never
  wait for a frame of visuals; dropping a frame is invisible, an audio
  dropout is not.
* The real pixel bounds of every display, so "fullscreen" can be a
  borderless window laid exactly over the projector instead of exclusive
  fullscreen, which minimises or flickers as soon as the DJ clicks back
  into their software on the other screen.

Every function is safe to call anywhere and does nothing off Windows.
"""

from __future__ import annotations

import ctypes
import glob
import os
import sys


def enable_dpi_awareness() -> str:
    """Make the process per-monitor DPI aware. Returns the mode obtained.

    Must run before SDL's video subsystem starts. Tries the newest API first:
    per-monitor v2 (Windows 10 1703+), then per-monitor (8.1+), then the
    Vista-era system-wide flag.
    """
    if sys.platform != "win32":
        return "n/a"
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == (HANDLE)-4
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except (AttributeError, OSError):
        pass
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE == 2. S_OK == 0; E_ACCESSDENIED means
        # it was already set (e.g. by a manifest), which is fine too.
        if ctypes.windll.shcore.SetProcessDpiAwareness(2) in (0, -2147024891):
            return "per-monitor"
    except (AttributeError, OSError):
        pass
    try:
        if ctypes.windll.user32.SetProcessDPIAware():
            return "system"
    except (AttributeError, OSError):
        pass
    return "unaware"


def lower_priority() -> bool:
    """Run the whole process at BELOW_NORMAL priority.

    The scheduler then always prefers the DJ software (and everything else at
    normal priority) when the CPU is contended. The audio capture is not hurt:
    PortAudio's own thread delivers into a buffer that holds seconds of audio.
    """
    if sys.platform != "win32":
        return False
    BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
    try:
        # A private handle on kernel32, so the prototypes below don't leak
        # into ctypes.windll for everyone else. HANDLE is pointer-sized: left
        # as ctypes' default int, the pseudo handle -1 is passed as 32 bits on
        # x64 and the call fails.
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        return bool(k32.SetPriorityClass(k32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS))
    except (AttributeError, OSError):
        return False


def _user32():
    """Private user32 handle with pointer-sized prototypes (see lower_priority)."""
    u32 = ctypes.WinDLL("user32")
    u32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    u32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    return u32


class _WinRect(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def window_position(hwnd: int) -> tuple[int, int] | None:
    """Top-left of a window's outer frame, in desktop pixels."""
    if sys.platform != "win32":
        return None
    r = _WinRect()
    if not _user32().GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return r.left, r.top


def move_window(hwnd: int, x: int, y: int) -> bool:
    """Move a window without resizing it, raising it or stealing focus.

    Not activating matters: aux may be re-placed while the DJ is typing in
    their software, and must not take the keyboard away from it.
    """
    if sys.platform != "win32":
        return False
    SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0004, 0x0010
    return bool(_user32().SetWindowPos(hwnd, None, x, y, 0, 0,
                                       SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE))


class _Rect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int),
                ("w", ctypes.c_int), ("h", ctypes.c_int)]


def _sdl():
    """The SDL2 library pygame-ce itself loaded, for the display queries
    pygame does not expose (bounds and names). Same library, same display
    numbering as `set_mode(display=N)`."""
    import pygame
    here = os.path.dirname(pygame.__file__)
    names = (["SDL2.dll"] if sys.platform == "win32" else ["libSDL2*.so*", "libSDL2*.dylib"])
    dirs = [here, os.path.join(os.path.dirname(here), "pygame_ce.libs"),
            os.path.join(here, ".dylibs")]
    for d in dirs:
        for pattern in names:
            for path in glob.glob(os.path.join(d, pattern)):
                try:
                    lib = ctypes.CDLL(path)
                    lib.SDL_GetDisplayName.restype = ctypes.c_char_p
                    return lib
                except OSError:
                    continue
    return None


def displays() -> list[dict]:
    """index, name, x, y, w, h, hz for every display, in SDL's numbering.

    pygame's video subsystem must already be initialised. Positions are in
    desktop pixels; they are only true physical pixels once DPI awareness is
    on, which is why it is enabled before anything else.
    """
    import pygame
    sizes = pygame.display.get_desktop_sizes()
    rates = pygame.display.get_desktop_refresh_rates()
    sdl = _sdl()
    out = []
    for i, (w, h) in enumerate(sizes):
        d = {"index": i, "name": "?", "x": None, "y": None, "w": w, "h": h,
             "hz": rates[i] if i < len(rates) else 0}
        if sdl is not None:
            r = _Rect()
            if sdl.SDL_GetDisplayBounds(i, ctypes.byref(r)) == 0:
                d.update(x=r.x, y=r.y, w=r.w, h=r.h)
            name = sdl.SDL_GetDisplayName(i)
            if name:
                d["name"] = name.decode("utf-8", "replace")
        out.append(d)
    return out


# -- global hotkeys ------------------------------------------------------------

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x4000
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012


class GlobalHotkeys:
    """System-wide Ctrl+Alt+<key> shortcuts while another app has focus.

    During a set the keyboard focus lives in the DJ software, so aux's own
    keys are dead. RegisterHotKey asks Windows for a handful of exact key
    combinations and nothing else: unlike a low-level keyboard hook it never
    sees, delays or swallows any other keystroke, so the DJ software keeps
    receiving every key it uses. A combination another program already owns
    simply fails to register and is reported, rather than stolen.

    Windows delivers WM_HOTKEY to the thread that registered the keys, so a
    small thread owns them and runs a message loop; the render loop collects
    the action names with poll().
    """

    def __init__(self, bindings: dict[str, tuple[int, bool]]):
        """bindings: action -> (virtual-key code, repeat while held[, shift])."""
        import queue
        self.bindings = dict(bindings)
        self.registered: list[str] = []
        self.failed: list[str] = []
        self._events: queue.SimpleQueue = queue.SimpleQueue()
        self._thread_id = 0
        self._ready = None

    def start(self) -> bool:
        if sys.platform != "win32":
            return False
        import threading
        self._ready = threading.Event()
        threading.Thread(target=self._loop, name="aux-hotkeys", daemon=True).start()
        self._ready.wait(2.0)
        return bool(self.registered)

    def _loop(self) -> None:
        from ctypes import wintypes
        u32 = ctypes.WinDLL("user32")
        k32 = ctypes.WinDLL("kernel32")
        u32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
        u32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                    ctypes.c_uint, ctypes.c_uint]
        self._thread_id = k32.GetCurrentThreadId()

        names = list(self.bindings)
        for i, name in enumerate(names, start=1):
            vk, repeat, *rest = self.bindings[name]
            mods = (MOD_CONTROL | MOD_ALT | (MOD_SHIFT if rest and rest[0] else 0)
                    | (0 if repeat else MOD_NOREPEAT))
            # hwnd NULL: the message goes to this thread's queue.
            (self.registered if u32.RegisterHotKey(None, i, mods, vk) else self.failed).append(name)
        self._ready.set()

        msg = wintypes.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and 1 <= msg.wParam <= len(names):
                self._events.put(names[msg.wParam - 1])
        for i in range(1, len(names) + 1):
            u32.UnregisterHotKey(None, i)

    def poll(self) -> list[str]:
        out = []
        while True:
            try:
                out.append(self._events.get_nowait())
            except Exception:
                return out

    def stop(self) -> None:
        if self._thread_id:
            u32 = ctypes.WinDLL("user32")
            u32.PostThreadMessageW.argtypes = [ctypes.c_uint32, ctypes.c_uint,
                                               ctypes.c_void_p, ctypes.c_void_p]
            u32.PostThreadMessageW(self._thread_id, WM_QUIT, None, None)
            self._thread_id = 0
