"""Audit archived image-bound evidence and rerank plans with the current BC model."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import cv2
import torch

from .capture import read_image
from .client_actions import value
from .ui_intent_plan import buy_overlay, card_plans, freeze_overlay, freeze_plan
from .ui_intent_validator import compare_intents
from partial_agent.inference import PartialRecommender
from partial_agent.observation import HISTORY, encode


def audit(root, output, agent, stop):
    output.mkdir(parents=True, exist_ok=False)
    roots = [root/name for name in ('runs', 'vision_data', 'vision_sequences', 'tests/fixtures')]
    images = {p for directory in roots for p in directory.rglob('*') if p.suffix.lower() in ('.png','.jpg','.jpeg')}
    candidates = sorted((root/'runs').rglob('frame_*_report.json'))
    default_profile = json.loads((root/'hs_observer/live_profile.json').read_text(encoding='utf-8'))
    counts, blockers, planned = Counter(), Counter(), Counter()
    used, seen = set(), set()
    previous_directory = None
    history = []
    profile = default_profile
    best_spells = []
    with (output/'frames.jsonl').open('x', encoding='utf-8') as stream:
        for path in candidates:
            if stop.exists():
                counts['stopped'] = 1
                break
            image = path.with_name(path.name.replace('_report.json', '.png'))
            if image not in images:
                counts['missing_original_image'] += 1
                continue
            used.add(image)
            if path.parent != previous_directory:
                history = []
                previous_directory = path.parent
                manifest = path.parent/'session.json'
                profile = (json.loads(manifest.read_text(encoding='utf-8')).get('profile', default_profile)
                           if manifest.is_file() else default_profile)
            report = json.loads(path.read_text(encoding='utf-8'))
            state = report.get('current_observation', {})
            if not state.get('client_evidence_frame'):
                counts['no_pixel_bound_observation'] += 1
                continue
            frame = read_image(image)
            token = sha256(frame.tobytes()).hexdigest()
            if token != state['client_evidence_frame']:
                counts['pixel_binding_mismatch'] += 1
                continue
            history = (history+[encode(report.get('reconstruction') or state)])[-HISTORY:]
            # Prefer original live sessions, then other matching reports. Do not
            # count repeated copies of the same screenshot as new plans.
            if token in seen:
                counts['duplicate_pixels'] += 1
                continue
            seen.add(token)
            counts['distinct_evaluated'] += 1
            counts['shopping'] += value(state.get('phase', {})) == 'shopping'
            frame_id = image.stem
            validated = compare_intents(report, frame, profile, frame_id, None,
                                        age_seconds=None, window_current=None, image_only=True)
            observed = {**report, 'ui_intent_validation': validated}
            plans = card_plans(observed, frame, profile, frame_id, window_current=None, image_only=True)
            plans.append(freeze_plan(observed, frame, profile, frame_id, window_current=None, image_only=True))
            scores = agent.logits(history)
            order = torch.argsort(scores, descending=True, stable=True).tolist()
            rank = {action: index+1 for index, action in enumerate(order)}
            usable = []
            for intent, plan in zip(
                    [i for i in validated['intents'] if i['intent'] != 'freeze']+[validated['intents'][0]], plans):
                action = intent['action']
                plan.update(action=action, model_rank=rank[action])
                if intent.get('object_type') == 'SPELL' and intent.get('cost') is not None:
                    counts['spells_with_current_price'] += 1
                    if intent.get('affordability') == 'sufficient':
                        counts['affordable_spells'] += 1
                        best_spells.append(dict(image=str(image.relative_to(root)), action=action,
                                                price=intent['cost'], gold=intent['gold'], reasons=plan['reasons']))
                if plan['status'] != 'planned':
                    blockers.update((plan['intent'], reason) for reason in set(plan['reasons']))
                    continue
                planned[plan['intent']] += 1
                usable.append(action)
                name = f"{counts['distinct_evaluated']:04d}_{plan['intent']}_{action}.png"
                overlay = freeze_overlay if plan['intent'] == 'freeze' else buy_overlay
                cv2.imencode('.png', overlay(frame, plan))[1].tofile(str(output/name))
                plan['overlay'] = name
            stream.write(json.dumps(dict(image=str(image.relative_to(root)), phase=value(state.get('phase', {})),
                                         bc_top=order[:5], chosen=min(usable,key=rank.get) if usable else None,
                                         plans=plans, input_sent=False), ensure_ascii=False)+'\n')
    summary = dict(mode='DRY_RUN', input_sent=False, execution_allowed=False, inventory_images=len(images),
                   reports=len(candidates), images_without_matched_report=len(images-used), counts=dict(counts),
                   planned={kind: planned[kind] for kind in ('buy','play','sell','freeze')},
                   blockers=[dict(intent=kind, reason=reason, count=count) for (kind,reason),count in blockers.most_common()],
                   affordable_spell_candidates=best_spells)
    (output/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    (output/'images_without_matched_report.txt').write_text(
        '\n'.join(str(path.relative_to(root)) for path in sorted(images-used)), encoding='utf-8')
    return summary


if __name__ == '__main__':
    from first_hs_match import CHECKPOINT

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--stop', type=Path, default=Path('runs/STOP_OFFLINE_UI_AUDIT'))
    parser.add_argument('--checkpoint', type=Path, default=CHECKPOINT)
    args = parser.parse_args()
    result = audit(Path.cwd(), args.output, PartialRecommender(args.checkpoint), args.stop)
    print(result['counts'], result['planned'])
