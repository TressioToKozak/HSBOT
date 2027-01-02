"""Emergency stop of the mouse transport, with Win32 input replaced: no real cursor moves."""
from threading import Event, RLock

import pytest

from season15.app import SandboxMouse


def transport(stop_after):
    mouse = object.__new__(SandboxMouse)
    mouse.speed, mouse.dry_run, mouse.live_metadata, mouse.left_down = 1., False, None, False
    mouse.stopped, mouse.lock, mouse.sent = Event(), RLock(), []
    mouse._position = lambda x, y: (round(x), round(y))
    mouse._cursor = lambda: (0, 0)
    mouse._send = lambda flags, x=0, y=0: mouse.sent.append(flags)
    mouse.stop_requested = lambda: len(mouse.sent) >= stop_after
    return mouse


def test_drag_presses_and_releases_once():
    mouse = transport(10 ** 9)
    mouse.drag_and_drop(100, 100, 600, 500)
    assert mouse.sent.count(2) == mouse.sent.count(4) == 1 and mouse.sent[-1] == 4


def test_stop_during_a_drag_releases_the_button():
    probe = transport(10 ** 9)
    probe.drag_and_drop(100, 100, 600, 500)
    middle = probe.sent.index(2) + 5
    mouse = transport(middle)
    with pytest.raises(RuntimeError, match='Emergency stop'):
        mouse.drag_and_drop(100, 100, 600, 500)
    assert mouse.sent[-1] == 4 and not mouse.left_down and len(mouse.sent) == middle + 1
    with pytest.raises(RuntimeError):
        mouse.left_click(10, 10)
    assert len(mouse.sent) == middle + 1


def test_foreign_window_is_refused():
    import ctypes
    with pytest.raises(ValueError, match='owned by this process'):
        SandboxMouse(ctypes.windll.user32.GetDesktopWindow(), 1., lambda: False)
