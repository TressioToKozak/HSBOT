"""Run with python -m unittest discover -s tests -p test_auto_evaluate_safety.py."""
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "auto_evaluate", Path(__file__).resolve().parents[1] / "auto_evaluate.py"
)
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


class EvaluationSafetyTests(unittest.TestCase):
    def test_exact_metrics_ignore_rounded_display(self):
        stdout = 'Top 4: 44.4%\nSrednie miejsce: 4.50\nMETRICS_JSON=' + json.dumps({
            'games': 200, 'top4_percent': 44.5, 'average_place': 4.505
        })
        with patch.object(evaluation.subprocess, 'run') as run:
            run.return_value.stdout = stdout
            self.assertEqual(evaluation.evaluate(Path('candidate.pt')), (44.5, 4.505))

    def test_missing_or_incomplete_metrics_rejected(self):
        for stdout in ('', 'METRICS_JSON=' + json.dumps({
            'games': 1, 'top4_percent': 100, 'average_place': 1
        })):
            with self.subTest(stdout=stdout), patch.object(evaluation.subprocess, 'run') as run:
                run.return_value.stdout = stdout
                with self.assertRaises(RuntimeError):
                    evaluation.evaluate(Path('candidate.pt'))

    def test_failed_evaluation_propagates(self):
        with patch.object(evaluation.subprocess, 'run') as run:
            run.side_effect = subprocess.CalledProcessError(1, 'evaluate_ppo.py')
            with self.assertRaises(subprocess.CalledProcessError):
                evaluation.evaluate(Path('candidate.pt'))


if __name__ == '__main__':
    unittest.main()
