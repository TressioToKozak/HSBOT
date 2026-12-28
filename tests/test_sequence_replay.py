import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

from hs_observer.policy import Recommender
from hs_observer.replay import SequenceReplay
from hs_observer.tracker_fixtures import write_demo
from hs_observer.recognition import NumberReader


def blocked_only_model():
    result=Recommender.__new__(Recommender)
    result.metadata=dict(num_features=3227,num_cards=124,num_actions=245)
    result.path='test_gate_no_network'
    result.model=Mock(side_effect=AssertionError('Incomplete replay must not invoke network'))
    return result


class ReplayTests(unittest.TestCase):
    def test_offline_replay_recovers_memory_but_never_invokes_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest=write_demo(Path(tmp)/'demo')
            model=blocked_only_model()
            replay=SequenceReplay(manifest,model)
            with contextlib.redirect_stdout(io.StringIO()): report=replay.run(Path(tmp)/'output')
            self.assertEqual(len(report['frames']),8)
            self.assertEqual(report['final']['additional_features_from_tracker'],217)
            self.assertEqual(report['final']['additional_cards_from_tracker'],9)
            self.assertEqual(report['final']['known_features'],1162)
            self.assertEqual(report['final']['known_cards'],33)
            self.assertTrue(all(frame['recommendation']=='blocked' for frame in report['frames']))
            model.model.assert_not_called()
            output=Path(report['output'])
            self.assertEqual(len(list(output.glob('panel_*.png'))),8)
            last=json.loads((output/'frame_0008.json').read_text(encoding='utf-8'))
            self.assertEqual(last['tracker']['remembered_opponents'],1)
            self.assertGreater(last['tracker']['unique_recovered_facts_total'],0)

    def test_new_sessions_do_not_share_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest=write_demo(Path(tmp)/'demo')
            data=json.loads(manifest.read_text())
            for i,entry in enumerate(data['frames']): entry.update(new_session=True,session_id=str(i))
            manifest.write_text(json.dumps(data),encoding='utf-8')
            replay=SequenceReplay(manifest,blocked_only_model())
            for _ in range(8):
                _,report=replay.step()
                self.assertEqual(report['tracker']['frames'],1)
                self.assertEqual(report['tracker']['recovered_confirmed_facts'],0)
            self.assertEqual(report['tracker']['remembered_opponents'],0)

    def test_native_masks_cannot_be_imported_through_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest=write_demo(Path(tmp)/'demo')
            observation=manifest.parent/'observation_00.json'
            data=json.loads(observation.read_text())
            data['native_mask']=[True]*245
            observation.write_text(json.dumps(data),encoding='utf-8')
            model=blocked_only_model();_,report=SequenceReplay(manifest,model).step()
            self.assertFalse(report['adapter']['legal_mask_known'])
            self.assertEqual(report['recommendation']['status'],'blocked')
            model.model.assert_not_called()

    def test_abbreviated_stats_not_converted_to_exact_integer(self):
        reader=NumberReader()
        import numpy as np
        outputs=[dict(text=['5.5k'],conf=[95])]*4
        with patch('hs_observer.recognition.pytesseract.image_to_data',side_effect=outputs):
            reading=reader.read(np.zeros((40,40,3),np.uint8),999,reject_abbreviations=True)
        self.assertIsNone(reading['value'])

    def test_version_conflict_visible_in_inference_blockers(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest=write_demo(Path(tmp)/'demo')
            observation=manifest.parent/'observation_01.json'
            data=json.loads(observation.read_text())
            data['client_version']['value']='99.0.0'
            observation.write_text(json.dumps(data),encoding='utf-8')
            model=blocked_only_model();replay=SequenceReplay(manifest,model)
            replay.step();_,report=replay.step()
            self.assertIn('tracker_unresolved_conflicts',report['adapter']['blockers'])
            self.assertEqual(report['recommendation']['status'],'blocked')
            model.model.assert_not_called()


if __name__=='__main__': unittest.main()
