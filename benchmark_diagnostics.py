"""Compare two DRY_RUN sessions over the same pixels."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median, quantiles
from collections import Counter

from hs_observer.knowledge import known


def confirmed_facts(report):
    state = report['current_observation']
    facts = {}

    def record(path, reading):
        if known(reading):
            facts[path] = reading['value']

    record('phase', state.get('phase'))
    for group in ('fields', 'rules'):
        for key, reading in state.get(group, {}).items():
            record(f'{group}.{key}', reading)
    for area, zone in state['zones'].items():
        for key in ('count', 'complete'):
            record(f'{area}.{key}', zone.get(key))
        for index, card in enumerate(zone.get('cards', [])):
            for key in ('slot', 'present', 'family', 'identity', 'kind', 'cost'):
                record(f'{area}.cards[{index}].{key}', card.get(key))
    return facts


def load_session(folder):
    reports = {}
    for path in sorted(folder.glob('frame_?????_report.json')):
        name = path.stem.removesuffix('_report')
        report = json.loads(path.read_text(encoding='utf-8'))
        digest = sha256((folder / (name+'.png')).read_bytes()).hexdigest()
        reports[name] = (digest, report)
    if not reports:
        raise ValueError(f'No frame reports in {folder}')
    return reports


def metrics(reports):
    ages = [report['frame_age_seconds'] for _, report in reports.values()]
    return dict(frames=len(ages), median_ms=round(median(ages)*1000, 2),
                p95_ms=round((quantiles(ages, n=100, method='inclusive')[94]
                              if len(ages)>1 else ages[0])*1000, 2),
                below_five_seconds=sum(age<5 for age in ages),
                approved_plans=sum(r['mouse_trace']['status']=='planned' for _,r in reports.values()),
                previews=sum(len(r.get('card_previews',[])) for _,r in reports.values()),
                floating_cards=sum(len(r.get('floating_cards',[])) for _,r in reports.values()))


def score_labels(reports, labels):
    scores = Counter(correct=0, incorrect=0, unconfirmed=0,
                     matching_overlay_counts=0, extra_overlay_candidates=0,
                     missed_overlay_candidates=0)
    for name, expected in labels.items():
        report = reports[name][1]
        facts = confirmed_facts(report)
        for path, value in expected['facts'].items():
            if path not in facts:
                scores['unconfirmed'] += 1
            else:
                scores['correct' if facts[path] == value else 'incorrect'] += 1
        for key, count in expected['overlays'].items():
            found = len(report.get(key, []))
            scores['matching_overlay_counts'] += int(found == count)
            scores['extra_overlay_candidates'] += max(0, found-count)
            scores['missed_overlay_candidates'] += max(0, count-found)
    return dict(scores)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--labels', type=Path, help='Manually checked facts and overlay counts')
    args = parser.parse_args()
    before, after = load_session(args.before), load_session(args.after)
    if {k:v[0] for k,v in before.items()} != {k:v[0] for k,v in after.items()}:
        parser.error('Sessions must contain the same frame PNGs')
    differences = {}
    legal_mask_differences = []
    for name, (_, old) in before.items():
        new = after[name][1]
        old_facts, new_facts = confirmed_facts(old), confirmed_facts(new)
        delta = {key:[old_facts.get(key),new_facts.get(key)]
                 for key in sorted(old_facts.keys() | new_facts.keys())
                 if old_facts.get(key) != new_facts.get(key)}
        if delta:
            differences[name] = delta
        if old['visible_actions']['values'] != new['visible_actions']['values']:
            legal_mask_differences.append(name)
    result = dict(before=metrics(before), after=metrics(after),
                  confirmed_fact_differences=differences,
                  legal_mask_difference_frames=legal_mask_differences)
    if args.labels:
        labels = json.loads(args.labels.read_text(encoding='utf-8'))
        if labels.keys() != before.keys():
            parser.error('Labels must cover all frames in both sessions')
        result['label_check'] = dict(before=score_labels(before, labels),
                                     after=score_labels(after, labels))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
