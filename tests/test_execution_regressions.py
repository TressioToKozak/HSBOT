import unittest
from unittest.mock import Mock
from test_live_execution import report
from hs_observer.live_execution import LiveExecutionSession
from mouse_controller import MouseController


class ExecutionRegressions(unittest.TestCase):
    def setUp(self):
        self.mouse = Mock(target_pid=42)
        self.effect = Mock(return_value={'status':'confirmed'})
        self.window = Mock(return_value=True)
        self.session = LiveExecutionSession(clock=lambda:10, window_check=self.window,
            controller_factory=Mock(return_value=self.mouse), verifier=self.effect,
            legacy_contract=Mock(return_value=None))

    def submit(self, r, **kw):
        return self.session.step(r, 'frame_1', 'digest', 'current-frame', 9, **kw)

    def test_illegal_ranked_row(self):
        r = report()
        r['move_report']['selection']['ranking'][1]['legality'] = 'illegal'
        self.assertEqual(self.submit(r)['status'], 'blocked')
        self.mouse.drag_and_drop.assert_not_called()

    def test_pending_requires_bound_pixels(self):
        self.submit(report())
        result = self.session.step(report(), 'frame_2', 'new', 'different-token', 10)
        self.assertEqual(result['status'], 'pending')
        self.effect.assert_not_called()

    def test_pre_dispatch_capture_cannot_verify(self):
        self.submit(report())
        result = self.session.step(report(), 'frame_2', 'new', 'current-frame', 9.5)
        self.assertEqual(result['status'], 'pending')
        self.effect.assert_not_called()

    def test_focus_lost_during_journal(self):
        def lose_focus(attempt):
            self.window.return_value = False
        self.assertTrue(self.submit(report(), before_input=lose_focus)['stop'])
        self.mouse.drag_and_drop.assert_not_called()

    def test_wait_selected_before_lower_ranked_freeze(self):
        r = report()
        r['move_report']['selection']['selected'] = dict(action=0, status='diagnostic_legal_ui_proposal')
        r['move_report']['selection']['ranking'] = [dict(action=0,rank=1),dict(action=2,rank=2)]
        r['ui_intent_plan'] = dict(status='planned', frame_id='frame_1', window_id=42,
            contract=dict(action=2,status='confirmed',frame_id='frame_1',frame_token='current-frame',window_id=42),
            target=dict(kind='click_preview',frame_kind='source',client_pixels=[100,200],frame_sha256='current-frame'))
        self.assertEqual(self.submit(r)['status'], 'waiting')
        self.mouse.left_click.assert_not_called()

    def test_cursor_moved_before_press(self):
        c = MouseController()
        c.dry_run = False
        c.live_metadata = {'window':{'id':42}}
        c.user = Mock()
        c.user.GetAsyncKeyState.return_value = 0
        c.user.GetCursorPos.return_value = 1
        c.user.ClientToScreen.return_value = 1
        c._position = Mock(return_value=(10,20))
        c._send = Mock()
        with self.assertRaises(RuntimeError):
            c.left_click(100, 200)
        self.assertNotIn(2, [call.args[0] for call in c._send.call_args_list])

    def test_confirmed_freeze_cannot_be_immediately_undone(self):
        r = report()
        r['current_observation']['fields'] = dict(frozen=dict(value=False,status='confirmed'))
        r['ui_intent_plan'] = dict(status='planned', frame_id='frame_1', window_id=42,
            contract=dict(action=2,status='confirmed',frame_id='frame_1',frame_token='current-frame',window_id=42),
            target=dict(kind='click_preview',frame_kind='source',client_pixels=[100,200],frame_sha256='current-frame'))
        r['move_report']['selection']['ranking'] = [dict(action=2,rank=1)]
        self.assertEqual(self.submit(r)['status'], 'submitted')
        self.assertEqual(self.session.step(r,'frame_2','changed','current-frame',10)['status'],'verified')
        r['ui_intent_plan']['frame_id'] = 'frame_3'
        r['ui_intent_plan']['contract']['frame_id'] = 'frame_3'
        self.assertEqual(self.session.step(r,'frame_3','animated','current-frame',10)['status'],'waiting')
        self.mouse.left_click.assert_called_once()

    def test_skip_selected_without_plan(self):
        r = report()
        r['move_report']['selection']['selected'] = dict(action=9,rank=1)
        result = self.submit(r)
        self.assertEqual((result['action'],result['model_rank']), (8,2))
        self.mouse.drag_and_drop.assert_called_once()

    def test_freeze_requires_known_initial_value(self):
        r = report()
        r['ui_intent_plan'] = dict(status='planned', frame_id='frame_1', window_id=42,
            contract=dict(action=2,status='confirmed',frame_id='frame_1',frame_token='current-frame',window_id=42),
            target=dict(kind='click_preview',frame_kind='source',client_pixels=[100,200],frame_sha256='current-frame'))
        r['move_report']['selection']['ranking'] = [dict(action=2,rank=1)]
        self.assertEqual(self.submit(r)['status'], 'blocked')
        self.mouse.left_click.assert_not_called()

    def test_absolute_pixel_round_trip(self):
        from mouse_controller import _absolute_pixel
        for size in (1080,1920,3840,5120,65536):
            for x in range(size):
                self.assertEqual(_absolute_pixel(x,size)*size//65536,x)
        with self.assertRaises(ValueError):
            _absolute_pixel(1,65537)

    def test_provisional_wait_does_not_hide_validated_buy(self):
        r = report()
        r['move_report']['selection']['selected'] = dict(action=0,status='diagnostic_legal_ui_proposal')
        self.assertEqual(self.submit(r)['action'],8)
        self.mouse.drag_and_drop.assert_called_once()
