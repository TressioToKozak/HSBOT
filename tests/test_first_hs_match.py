import argparse
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import torch

from first_hs_match import HumanGate, Journal, CHECKPOINT, ROOT, run
from hs_observer.knowledge import fact
from partial_agent.inference import PartialRecommender
from partial_agent.observation import encode


def state():
    return dict(fields={}, zones={}, hero={}, rules={}, controls={}, phase=fact())


class MatchGateTests(unittest.TestCase):
    def agent(self):
        agent = Mock()
        agent.contract = {'client_version': 'test'}
        agent.logits.return_value = torch.arange(245, dtype=torch.float32)
        return agent

    def test_subset_is_not_oracle_mask_and_excludes_best_illegal_score(self):
        result = HumanGate('f', 'hash', [0, 8], 0).choose(self.agent(), state(), [], 'f', 'hash', monotonic=1)
        self.assertEqual(result['action'], 8)
        self.assertFalse(result['full_mask_known'])
        self.assertEqual(result['legality_source'], 'human_verified_subset')

    def test_stale_wrong_frame_and_wrong_pixels(self):
        for frame, digest, timestamp in [('g','hash',1), ('f','other',1), ('f','hash',21)]:
            with self.assertRaises(ValueError):
                HumanGate('f','hash',[0],0).choose(self.agent(),state(),[] ,frame,digest,monotonic=timestamp)

    def test_one_use_only(self):
        gate = HumanGate('f','hash',[0],0)
        gate.choose(self.agent(),state(),[],'f','hash',monotonic=1)
        with self.assertRaises(ValueError): gate.choose(self.agent(),state(),[],'f','hash',monotonic=2)

    def test_combat_conflicts_and_version_mismatch_block(self):
        for kind in ('combat','conflict','version'):
            s=state(); agent=self.agent()
            if kind=='combat': s['phase']=fact('combat','confirmed')
            if kind=='version': s['client_version']=fact('different','confirmed')
            with self.assertRaises(ValueError):
                HumanGate('f','hash',[0],0).choose(agent,s,[],'f','hash',kind=='conflict',monotonic=1)
            agent.logits.assert_not_called()

    def test_invalid_evidence(self):
        for actions in ([], [-1], [245], [True], ['0']):
            with self.assertRaises(ValueError): HumanGate('f','h',actions)

    def test_actual_student_handles_unknown_state_without_mutation(self):
        agent=PartialRecommender(CHECKPOINT); s=state(); before=copy.deepcopy(s)
        result=HumanGate('f','h',[0,1]).choose(agent,s,[encode(s)],'f','h')
        self.assertIn(result['action'], [0,1]); self.assertEqual(s,before)

    def test_journal_creates_distinct_sessions(self):
        with tempfile.TemporaryDirectory() as root:
            a,b=Journal(root),Journal(root)
            self.assertNotEqual(a.path,b.path)
            a.event('error',message='test')
            self.assertEqual(json.loads((a.path/'events.jsonl').read_text())['event'],'error')

    def test_offline_real_screenshot_end_to_end(self):
        with tempfile.TemporaryDirectory() as root:
            args=argparse.Namespace(checkpoint=CHECKPOINT,profile=None,
                image=ROOT/'vision_data/hearthstone_screen.png',delay=0,output_root=Path(root))
            replies=iter(['', '0,1', 'TAK', 'odrzucono', 'q'])
            with patch('first_hs_match.capture_window', side_effect=AssertionError('offline capture forbidden')):
                folder=run(args,ask=lambda _:next(replies))
            events=[json.loads(line) for line in (folder/'events.jsonl').read_text(encoding='utf-8').splitlines()]
            decisions=[e for e in events if e['event']=='decision']
            self.assertEqual(len(decisions),1)
            self.assertIn(decisions[0]['action'],[0,1])
            self.assertFalse(events[-1]['completed_match'])
            self.assertTrue((folder/'frame_00001_panel.png').exists())


if __name__=='__main__': unittest.main()
