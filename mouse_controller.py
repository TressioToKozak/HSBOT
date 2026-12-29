"""Win32 mouse transport with explicit, foreground-only window binding."""

import ctypes as C
from ctypes import wintypes as W
import logging
import math
import os
from threading import Event, RLock


DRY_RUN = True
LOG = logging.getLogger(__name__)


class MouseInput(C.Structure):
    # Win32 LONG/DWORD are 32-bit even when the host running tests is LP64.
    _fields_ = [("dx", C.c_int32), ("dy", C.c_int32), ("mouseData", C.c_uint32),
                ("dwFlags", C.c_uint32), ("time", C.c_uint32), ("dwExtraInfo", C.c_size_t)]


class InputData(C.Union):
    _fields_ = [("mouse", MouseInput)]


class Input(C.Structure):
    _anonymous_ = ("data",)
    _fields_ = [("type", C.c_uint32), ("data", InputData)]


def _absolute_pixel(offset, size):
    if not (0 <= offset < size <= 65536):
        raise ValueError("Virtual desktop cannot be mapped exactly")
    return ((2*offset+1)*65536)//(2*size)


class MouseController:
    """Coordinates are relative to the target window's client area."""

    def __init__(self, hwnd=None, *, dry_run=DRY_RUN, live_metadata=None,
                 stop_requested=None):
        self.hwnd = hwnd
        self.dry_run = dry_run
        self.stopped = Event()
        self.lock = RLock()
        self.left_down = False
        self.live_metadata = live_metadata
        self.stop_requested = stop_requested
        self.target_pid = None
        if dry_run:
            return
        if os.name != "nt" or not hwnd:
            raise ValueError("A Windows test window is required")
        self.user = C.WinDLL("user32", use_last_error=True)
        signatures = {
            "SendInput": ([W.UINT, C.POINTER(Input), C.c_int], W.UINT),
            "GetForegroundWindow": ([], W.HWND),
            "GetWindowThreadProcessId": ([W.HWND, C.POINTER(W.DWORD)], W.DWORD),
            "GetClientRect": ([W.HWND, C.POINTER(W.RECT)], W.BOOL),
            "ClientToScreen": ([W.HWND, C.POINTER(W.POINT)], W.BOOL),
            "WindowFromPoint": ([W.POINT], W.HWND),
            "GetAncestor": ([W.HWND, W.UINT], W.HWND),
            "GetSystemMetrics": ([C.c_int], C.c_int),
            "GetCursorPos": ([C.POINTER(W.POINT)], W.BOOL),
            "GetAsyncKeyState": ([C.c_int], C.c_short),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(self.user, name)
            fn.argtypes, fn.restype = args, result
        owner = W.DWORD()
        if not self.user.GetWindowThreadProcessId(hwnd, C.byref(owner)) or not owner.value:
            raise RuntimeError("Cannot identify target window")
        self.target_pid = owner.value
        if live_metadata is not None:
            # External input is an explicit opt-in tied to the current capture,
            # not a change to the original own-process test-window contract.
            if (live_metadata.get("source") != "foreground_client_mss_physical_pixels"
                    or live_metadata.get("window", {}).get("id") != hwnd):
                raise ValueError("A live target requires current capture metadata")
            self._check_live_window()
        elif owner.value != os.getpid():
            raise ValueError("Target must be a test window owned by this process")

    def _check_live_window(self):
        if self.live_metadata is None:
            return
        from hs_observer.capture import window_still_matches
        owner = W.DWORD()
        if (window_still_matches(self.live_metadata) is not True
                or not self.user.GetWindowThreadProcessId(self.hwnd, C.byref(owner))
                or owner.value != self.target_pid):
            raise RuntimeError("Live target window changed or lost focus")

    def _send(self, flags, x=0, y=0):
        event = Input(type=0, mouse=MouseInput(x, y, 0, flags, 0, 0))
        if hasattr(C, "set_last_error"):
            C.set_last_error(0)
        count = self.user.SendInput(1, C.byref(event), C.sizeof(event))
        if count != 1:
            error = C.get_last_error() if hasattr(C, "get_last_error") else 0
            LOG.error("SendInput inserted %s of 1 events, Win32 error %s", count, error)
            raise OSError(error, "SendInput did not insert the mouse event")

    def _position(self, x, y):
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in (x, y)):
            raise ValueError("Invalid mouse coordinates")
        if self.dry_run:
            return None
        self._check_live_window()
        rect = W.RECT()
        if self.user.GetForegroundWindow() != self.hwnd:
            raise RuntimeError("Test window is not in the foreground")
        if not self.user.GetClientRect(self.hwnd, C.byref(rect)):
            raise C.WinError(C.get_last_error())
        x, y = round(x), round(y)
        if not (0 <= x < rect.right and 0 <= y < rect.bottom):
            raise ValueError("Mouse coordinates outside the client area")
        point = W.POINT(x, y)
        if not self.user.ClientToScreen(self.hwnd, C.byref(point)):
            raise C.WinError(C.get_last_error())
        if self.user.GetAncestor(self.user.WindowFromPoint(point), 2) != self.hwnd:
            raise RuntimeError("Mouse target is obscured")
        left, top, width, height = (self.user.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        if not (left <= point.x < left + width and top <= point.y < top + height):
            raise ValueError("Mouse coordinates outside the virtual desktop")
        # SendInput truncates normalized coordinates. Aim at each pixel's centre.
        return _absolute_pixel(point.x-left, width), _absolute_pixel(point.y-top, height)

    def _check_running(self):
        if self.stop_requested is not None and self.stop_requested():
            self.stopped.set()
        if (not self.dry_run and self.live_metadata is not None
                and self.user.GetAsyncKeyState(0x1B) & 0x8000):
            self.stopped.set()
        if self.stopped.is_set():
            raise RuntimeError("Emergency stop is active")

    def _move(self, x, y):
        self._check_running()
        self._send(0x8000 | 0x4000 | 0x0001, *self._position(x, y))

    def move_mouse(self, x, y):
        with self.lock:
            self._check_running()
            if self.dry_run:
                self._position(x, y)
                LOG.info("DRY_RUN move (%s, %s)", x, y)
                return
            self._move(x, y)

    def left_click(self, x, y):
        self._gesture(x, y, None)

    def drag_and_drop(self, x1, y1, x2, y2):
        self._gesture(x1, y1, (x2, y2))

    def _gesture(self, x, y, destination):
        with self.lock:
            self._check_running()
            self._position(x, y)
            if destination is not None:
                self._position(*destination)
            if self.dry_run:
                LOG.info("DRY_RUN %s (%s, %s) destination=%s",
                         "drag" if destination else "click", x, y, destination)
                return
            if self.left_down:
                raise RuntimeError("Previous button release failed")
            try:
                self._move(x, y)
                self.stopped.wait(0.025)
                self._check_running()
                self._position(x, y)
                if self.live_metadata is not None:
                    expected, actual = W.POINT(round(x), round(y)), W.POINT()
                    if (not self.user.ClientToScreen(self.hwnd, C.byref(expected))
                            or not self.user.GetCursorPos(C.byref(actual))
                            or (actual.x, actual.y) != (expected.x, expected.y)
                            or self.user.GetAsyncKeyState(0x01) & 0x8000):
                        raise RuntimeError("Cursor moved or left button already held")
                    self._check_running()
                self._send(0x0002)
                self.left_down = True
                self.stopped.wait(0.04)
                if destination is not None:
                    for step in range(1, 9):
                        fraction = step / 8
                        self._move(x + (destination[0] - x) * fraction,
                                   y + (destination[1] - y) * fraction)
                        self.stopped.wait(0.015)
                self._check_running()
            finally:
                self.release_all()

    def release_all(self):
        """Release every button held by this controller."""
        with self.lock:
            if self.left_down:
                self._send(0x0004)
                self.left_down = False

    def emergency_stop(self):
        self.stopped.set()
        self.release_all()


def execute_plan(controller, plan, *, bounds=None):
    """Adapt the frame-bound click/drag plan used by ActionTransaction.issue."""
    if not isinstance(plan, dict):
        raise ValueError("Mouse plan must be a dictionary")
    kind = plan.get("kind")
    if bounds is not None:
        width, height = bounds
        if any(type(size) is not int or size <= 0 for size in (width, height)):
            raise ValueError("Invalid client bounds")

    def coordinates(key):
        point = plan.get(key)
        if not isinstance(point, dict):
            raise ValueError(f"Missing mouse point: {key}")
        x, y = point.get("x"), point.get("y")
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in (x, y)):
            raise ValueError(f"Invalid mouse point: {key}")
        if bounds is not None and not (x < width and y < height and round(x) < width and round(y) < height):
            raise ValueError(f"Mouse point outside client bounds: {key}")
        return x, y

    if kind == "wait":
        controller._check_running()
        LOG.info("Wait")
        return {"kind": "wait"}
    elif kind == "click":
        x, y = coordinates("point")
        controller.left_click(x, y)
        return {"kind": "click", "point": {"x": x, "y": y}}
    elif kind == "drag":
        x1, y1 = coordinates("from")
        x2, y2 = coordinates("to")
        controller.drag_and_drop(x1, y1, x2, y2)
        return {"kind": "drag", "from": {"x": x1, "y": y1}, "to": {"x": x2, "y": y2}}
    else:
        raise ValueError(f"Unsupported mouse plan: {kind!r}")

