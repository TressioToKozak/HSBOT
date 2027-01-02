from pathlib import Path
from functools import lru_cache

import cv2
import numpy as np


def read_image(path):
    image = cv2.imdecode(np.fromfile(Path(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Nie mozna odczytac obrazu: {path}")
    return image


@lru_cache(maxsize=48)
def _load_reference_crop(path, mtime_ns, size, rect, reference_size):
    image = crop_region(read_image(path), rect, reference_size).copy()
    image.flags.writeable = False
    return image


def reference_crop(path, rect, reference_size):
    """Cache only immutable calibration patches. Live frames bypass this cache."""
    path = Path(path)
    stat = path.stat()
    return _load_reference_crop(path, stat.st_mtime_ns, stat.st_size, tuple(rect), tuple(reference_size))


def capture_window(title="Hearthstone", with_metadata=False):
    """Capture visible client pixels only. Never access the game process.

    Require foreground so another window cannot silently contaminate recognition.
    """
    import ctypes
    from ctypes import wintypes
    from mss import MSS

    user = ctypes.WinDLL("user32", use_last_error=True)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user.IsIconic.argtypes = [wintypes.HWND]
    hwnd = user.GetForegroundWindow()
    name = ctypes.create_unicode_buffer(user.GetWindowTextLengthW(hwnd) + 1)
    user.GetWindowTextW(hwnd, name, len(name))
    if title.casefold() not in name.value.casefold() or user.IsIconic(hwnd):
        raise RuntimeError("Okno Hearthstone musi byc widoczne i aktywne.")
    rect, point = wintypes.RECT(), wintypes.POINT(0, 0)
    if not user.GetClientRect(hwnd, ctypes.byref(rect)) or not user.ClientToScreen(hwnd, ctypes.byref(point)):
        raise RuntimeError("Nie mozna odczytac granic okna.")
    if rect.right < 100 or rect.bottom < 100:
        raise RuntimeError("Nieprawidlowy rozmiar okna.")
    with MSS() as sct:
        frame = np.array(sct.grab(dict(left=point.x, top=point.y,
                                      width=rect.right, height=rect.bottom)))
    current_rect, current_point = wintypes.RECT(), wintypes.POINT(0, 0)
    if (user.GetForegroundWindow() != hwnd
            or not user.GetClientRect(hwnd, ctypes.byref(current_rect))
            or not user.ClientToScreen(hwnd, ctypes.byref(current_point))
            or (current_point.x, current_point.y, current_rect.right, current_rect.bottom)
            != (point.x, point.y, rect.right, rect.bottom)):
        raise RuntimeError("Okno zmienilo sie podczas przechwytywania klatki.")
    if frame.shape != (rect.bottom, rect.right, 4):
        raise RuntimeError("Rozmiar przechwyconej klatki nie zgadza sie z oknem.")
    image=cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
    if with_metadata:
        return image,dict(source='foreground_client_mss_physical_pixels',window=dict(id=int(hwnd),title=name.value),
                          screenshot=dict(width=rect.right,height=rect.bottom,originX=point.x,originY=point.y))
    return image


def window_still_matches(metadata):
    """Recheck the foreground client without capturing pixels or sending input."""
    if not metadata or metadata.get('source') != 'foreground_client_mss_physical_pixels':
        return None
    import ctypes
    from ctypes import wintypes

    window, shot = metadata['window'], metadata['screenshot']
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.IsIconic.argtypes = [wintypes.HWND]
    hwnd = user.GetForegroundWindow()
    if hwnd != window['id'] or user.IsIconic(hwnd):
        return False
    rect, point = wintypes.RECT(), wintypes.POINT()
    title = ctypes.create_unicode_buffer(len(window['title']) + 2)
    if not (user.GetClientRect(hwnd, ctypes.byref(rect))
            and user.ClientToScreen(hwnd, ctypes.byref(point))
            and user.GetWindowTextW(hwnd, title, len(title))):
        return None
    return (user.GetForegroundWindow() == hwnd and title.value == window['title']
            and (point.x, point.y, rect.right, rect.bottom)
            == (shot['originX'], shot['originY'], shot['width'], shot['height']))


def crop_region(image, rect, reference=(1920, 1080)):
    h, w = image.shape[:2]
    if abs(w / h - reference[0] / reference[1]) > 0.03:
        raise ValueError("Proporcje obrazu nie pasuja do profilu; skalibruj regiony dla tego kadru.")
    x, y, rw, rh = rect
    x, y, rw, rh = (round(x*w/reference[0]), round(y*h/reference[1]),
                    round(rw*w/reference[0]), round(rh*h/reference[1]))
    if min(x, y) < 0 or min(rw, rh) <= 0 or x+rw > w or y+rh > h:
        raise ValueError("Region poza obrazem")
    return image[y:y+rh, x:x+rw]
