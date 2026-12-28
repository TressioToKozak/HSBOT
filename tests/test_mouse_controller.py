import ctypes
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from mouse_controller import Input, MouseController, execute_plan


class MouseTransportTests(unittest.TestCase):
    def controller(self):
        controller = MouseController()
        controller.dry_run = False
        controller._position = Mock(return_value=(500, 600))
        controller.user = Mock()
        controller.user.SendInput.return_value = 1
        controller.stopped.wait = Mock()
        return controller

    def flags(self, controller):
        return [call.args[1]._obj.mouse.dwFlags
                for call in controller.user.SendInput.call_args_list]

    def test_click_and_drag_use_win32_layout_and_order(self):
        controller = self.controller()
        execute_plan(controller, {"kind": "click", "point": {"x": 10, "y": 20}})
        execute_plan(controller, {"kind": "drag", "from": {"x": 10, "y": 20},
                                  "to": {"x": 100, "y": 20}})
        move = 0xC001
        self.assertEqual(self.flags(controller), [move, 2, 4, move, 2] + [move] * 8 + [4])
        self.assertEqual(ctypes.sizeof(Input), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)
        self.assertFalse(controller.left_down)

    def test_failed_drag_move_releases_the_button(self):
        controller = self.controller()
        controller.user.SendInput.side_effect = [1, 1, 0, 1]
        with self.assertLogs("mouse_controller", level="ERROR"), self.assertRaises(OSError):
            controller.drag_and_drop(10, 20, 100, 20)
        self.assertEqual(self.flags(controller), [0xC001, 2, 0xC001, 4])
        self.assertFalse(controller.left_down)

    def test_emergency_stop_releases_and_latches(self):
        controller = self.controller()
        controller.left_down = True
        controller.emergency_stop()
        with self.assertRaisesRegex(RuntimeError, "Emergency stop"):
            controller.move_mouse(10, 20)
        self.assertEqual(self.flags(controller), [4])

    def test_dry_run_validates_and_logs_without_loading_user32(self):
        controller = MouseController()
        with self.assertLogs("mouse_controller", level="INFO") as logs:
            controller.drag_and_drop(10, 20, 100, 20)
        self.assertIn("DRY_RUN drag", logs.output[0])
        self.assertFalse(hasattr(controller, "user"))
        with self.assertRaises(ValueError):
            controller.left_click(float("nan"), 10)

    def test_invalid_drag_destination_blocks_entire_gesture(self):
        controller = self.controller()
        for end in ({"x": True, "y": 1}, {"x": 200, "y": 1}, {"x": 199.9, "y": 1}, {}):
            with self.subTest(end=end), self.assertRaises(ValueError):
                execute_plan(controller, {"kind": "drag", "from": {"x": 10, "y": 20},
                                          "to": end}, bounds=(200, 100))
        controller.user.SendInput.assert_not_called()


    def test_external_window_must_be_explicit_and_still_match_capture(self):
        metadata = dict(source='foreground_client_mss_physical_pixels',
                        window=dict(id=42, title='Hearthstone'),
                        screenshot=dict(width=1920,height=1080,originX=0,originY=0))
        user = Mock()
        def owner(hwnd, out):
            out._obj.value = 987654
            return 1
        user.GetWindowThreadProcessId.side_effect = owner
        check = Mock(return_value=True)
        capture = SimpleNamespace(window_still_matches=check)
        with patch('mouse_controller.os.name', 'nt'), \
                patch('mouse_controller.C.WinDLL', return_value=user, create=True), \
                patch.dict(sys.modules, {'hs_observer.capture': capture}):
            with self.assertRaisesRegex(ValueError, 'owned by this process'):
                MouseController(42, dry_run=False)
            controller = MouseController(42, dry_run=False, live_metadata=metadata)
            self.assertEqual(controller.target_pid, 987654)
            check.return_value = False
            with self.assertRaisesRegex(RuntimeError, 'changed or lost focus'):
                controller._position(10, 20)
        user.SendInput.assert_not_called()

    def test_escape_latches_live_stop_before_input(self):
        controller = self.controller()
        controller.live_metadata = {'window': {'id': 42}}
        controller.user.GetAsyncKeyState.return_value = 0x8000
        with self.assertRaisesRegex(RuntimeError, 'Emergency stop'):
            controller.left_click(10, 20)
        controller.user.SendInput.assert_not_called()
