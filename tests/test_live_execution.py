import unittest
from unittest.mock import Mock

from hs_observer.live_execution import LiveExecutionSession


def report():
    meta = dict(source='foreground_client_mss_physical_pixels',
                window=dict(id=42, title='Hearthstone'),
                screenshot=dict(width=1920, height=1080, originX=0, originY=0))
    token = 'current-frame'
    contract = dict(action=8, status='confirmed', frame_id='frame_1',
                    window_id=42, frame_token=token, blockers=[])
    plan = dict(action=8, status='planned', frame_id='frame_1', window_id=42,
                reasons=[], contract=contract,
                target=dict(kind='drag_preview', frame_sha256=token,
                            source=dict(client_pixels=[800, 400]),
                            destination=dict(client_pixels=[900, 900])))
    return dict(live_frame=True, capture_metadata=meta,
                current_observation=dict(phase=dict(status='confirmed', value='shopping'),
                                         client_evidence_frame=token),
                move_report=dict(selection=dict(ranking=[
                    dict(action=9, rank=1), dict(action=8, rank=2)])),
                ui_buy_intent_plans=[plan])


class LiveExecutionTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.window = Mock(return_value=True)
        self.verifier = Mock(return_value=dict(status='unknown'))
        self.controller = Mock(target_pid=123)
        self.factory = Mock(return_value=self.controller)
        self.stop_requested = Mock(return_value=False)
        self.session = LiveExecutionSession(clock=lambda: self.now,
            stop_requested=self.stop_requested, window_check=self.window,
            controller_factory=self.factory, verifier=self.verifier,
            legacy_contract=Mock(return_value=None))

    def submit(self, r=None, **kw):
        return self.session.step(r or report(), 'frame_1', 'shape-digest',
            'current-frame', 9.0, **kw)

    def test_selects_confirmed_ranked_plan_and_dispatches_exact_client_points(self):
        record = Mock()
        result = self.submit(before_input=record)
        self.assertEqual(result['status'], 'submitted')
        self.assertEqual(result['model_rank'], 2)
        self.assertTrue(result['input_sent'])
        record.assert_called_once()
        self.factory.assert_called_once()
        self.controller.drag_and_drop.assert_called_once_with(800, 400, 900, 900)
        self.assertEqual(self.session.summary()['pending_action'], 8)

    def test_never_sends_duplicate_or_second_command_until_effect_confirmed(self):
        self.submit()
        dup = self.submit()
        self.assertEqual(dup['status'], 'pending')
        self.verifier.assert_not_called()
        r = report()
        self.now = 11.0
        result = self.session.step(r, 'frame_2', 'new', 'current-frame', 10.9)
        self.assertEqual(result['status'], 'pending')
        self.verifier.return_value = dict(status='confirmed')
        result = self.session.step(r, 'frame_3', 'newer', 'current-frame', 10.9)
        self.assertEqual(result['status'], 'verified')
        self.controller.drag_and_drop.assert_called_once()
        self.assertIsNone(self.session.pending)

    def test_verification_timeout_latches_stop_without_retry(self):
        self.submit()
        self.now = 26
        result = self.session.step(report(), 'frame_2', 'new', 'current-frame', 25.9)
        self.assertEqual(result['status'], 'unverified_stop')
        self.assertTrue(result['stop'])
        self.controller.drag_and_drop.assert_called_once()
        self.controller.emergency_stop.assert_called_once()
        self.assertEqual(self.submit()['status'], 'stopped')

    def test_journal_delay_expires_only_the_unsubmitted_plan(self):
        def slow_journal(record):
            self.now = 17
        result = self.submit(before_input=slow_journal)
        self.assertEqual(result['reason'], 'preflight_expired_before_dispatch')
        self.assertFalse(result['stop'])
        self.controller.drag_and_drop.assert_not_called()
        self.assertEqual(self.session.attempted, 0)
        fresh = report()
        plan = fresh['ui_buy_intent_plans'][0]
        plan['frame_id'] = plan['contract']['frame_id'] = 'fresh'
        self.assertEqual(self.session.step(fresh, 'fresh', 'new', 'current-frame', 17)['status'], 'submitted')
        self.controller.drag_and_drop.assert_called_once()

    def test_no_archived_input(self):
        r = report()
        r['live_frame'] = False
        self.assertEqual(self.submit(r)['reason'], 'not_a_live_client_capture')
        self.factory.assert_not_called()

    def test_seven_second_frame_is_accepted(self):
        self.now = 16
        self.assertEqual(self.submit()['status'], 'submitted')

    def test_no_stale_input(self):
        self.now = 16.01
        self.assertEqual(self.submit()['reason'], 'capture_too_old')
        self.factory.assert_not_called()

    def test_no_input_if_window_unknown(self):
        self.window.return_value = None
        self.assertEqual(self.submit()['reason'], 'window_changed_or_not_foreground')
        self.factory.assert_not_called()

    def test_no_input_for_wrong_frame_or_uncertain_plan(self):
        for mutation in ('wrong_frame','unknown','offline','wrong_target','blocker'):
            with self.subTest(mutation=mutation):
                r = report()
                p = r['ui_buy_intent_plans'][0]
                if mutation == 'wrong_frame':
                    p['contract']['frame_token'] = 'old'
                elif mutation == 'unknown':
                    p['contract']['status'] = 'unknown'
                elif mutation == 'offline':
                    p['scope'] = 'offline_image_pixels'
                elif mutation == 'wrong_target':
                    p['target']['frame_sha256'] = 'old'
                else:
                    p['contract']['blockers'] = ['price_unknown']
                self.assertEqual(self.submit(r)['reason'], 'no_confirmed_ranked_plan')
        self.factory.assert_not_called()

    def test_gesture_error_is_unknown_and_latches_stop(self):
        self.controller.drag_and_drop.side_effect = OSError('send failed')
        r = self.submit()
        self.assertEqual(r['status'], 'execution_error')
        self.assertIsNone(r['input_sent'])
        self.assertEqual(self.submit()['status'], 'stopped')
        self.controller.drag_and_drop.assert_called_once()

    def test_stop_requested_prevents_input(self):
        self.stop_requested.return_value = True
        self.assertEqual(self.submit()['reason'], 'stop_requested')
        self.factory.assert_not_called()

    def test_live_window_lost_after_dispatch(self):
        self.submit()
        self.window.return_value = False
        self.assertTrue(self.submit()['stop'])
        self.controller.emergency_stop.assert_called_once()
        self.controller.drag_and_drop.assert_called_once()

    def test_journal_failure_prevents_input(self):
        record = Mock(side_effect=OSError('disk error'))
        with self.assertRaises(OSError):
            self.submit(before_input=record)
        self.controller.drag_and_drop.assert_not_called()

    def test_click_freeze_plan_from_bound_frame(self):
        r = report()
        r['current_observation']['fields'] = dict(frozen=dict(value=False,status='confirmed'))
        r['ui_buy_intent_plans'] = []
        r['ui_intent_plan'] = dict(status='planned', frame_id='frame_1',
          window_id=42, reasons=[], contract=dict(action=2,status='confirmed',
            frame_id='frame_1',frame_token='current-frame',window_id=42),
          target=dict(kind='click_preview',frame_kind='source',
            client_pixels=[1700,400],frame_sha256='current-frame'))
        r['move_report']['selection']['ranking'] = [dict(action=2,rank=1)]
        self.assertEqual(self.submit(r)['status'], 'submitted')
        self.controller.left_click.assert_called_once_with(1700, 400)

    def test_wait_is_not_an_input(self):
        r = report()
        r['recommendation'] = dict(status='ready',action=0,legality_source='confirmed_visible_constraints')
        r['execution_diagnostic'] = dict(executor_gate_passed=True,
            anticipated_target=dict(status='mapped',action=0,plan=dict(kind='wait')))
        r['move_report']['selection']['ranking'].insert(0,dict(action=0,rank=1))
        self.assertEqual(self.submit(r)['status'], 'waiting')
        self.factory.assert_not_called()

    def test_no_action_if_tracker_warning(self):
        r=report()
        r['move_report']['analysis_warning']='tracker_conflict'
        self.assertEqual(self.submit(r)['reason'], 'no_confirmed_ranked_plan')
        self.factory.assert_not_called()


if __name__ == '__main__':
    unittest.main()
