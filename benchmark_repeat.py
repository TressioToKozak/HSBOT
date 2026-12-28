"""Repeat an archived DRY_RUN with fresh caches on every pass."""
import argparse
import json
from pathlib import Path
from statistics import median, quantiles
import subprocess
import sys

from benchmark_diagnostics import confirmed_facts, load_session, metrics, score_labels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--reference', type=Path)
    parser.add_argument('--labels', type=Path)
    parser.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 3:
        parser.error('At least three repeats are required')
    args.output.mkdir(parents=True, exist_ok=False)
    reference = load_session(args.reference) if args.reference else None
    labels = json.loads(args.labels.read_text(encoding='utf-8')) if args.labels else None
    runs, ages = [], []
    for index in range(1, args.repeats+1):
        root = args.output / f'pass_{index}'
        command = [sys.executable, str(Path(__file__).with_name('first_hs_match.py')),
                   '--mode', 'diagnostic', '--replay-session', str(args.session),
                   '--output-root', str(root)]
        with (args.output / f'pass_{index}.log').open('wb') as log:
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
        folder, = root.iterdir()
        reports = load_session(folder)
        if reference and {k:v[0] for k,v in reports.items()} != {k:v[0] for k,v in reference.items()}:
            raise ValueError('Reference and replay PNGs differ')
        result = dict(run=index, session=str(folder), **metrics(reports))
        if reference:
            result['changed_confirmed_fact_frames'] = [
                name for name, (_, report) in reports.items()
                if confirmed_facts(report) != confirmed_facts(reference[name][1])]
            result['changed_mask_frames'] = [
                name for name, (_, report) in reports.items()
                if report['visible_actions']['values'] != reference[name][1]['visible_actions']['values']]
        if labels:
            result['quality'] = score_labels(reports, labels)
        result['timing_ms'] = json.loads((folder/'summary.json').read_text(encoding='utf-8'))['timing_ms']
        runs.append(result)
        ages.extend(report['frame_age_seconds'] for _,report in reports.values())
        print(json.dumps(result), flush=True)
    summary = dict(runs=runs, frames=len(ages), median_ms=round(median(ages)*1000,2),
                   p95_ms=round(quantiles(ages,n=100,method='inclusive')[94]*1000,2),
                   below_five_seconds=sum(age<5 for age in ages),
                   approved_plans=sum(run['approved_plans'] for run in runs))
    (args.output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')


if __name__ == '__main__':
    main()
