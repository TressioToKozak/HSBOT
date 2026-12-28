"""Read-only observer. Run --help for screenshot and live modes."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import uuid

from hs_observer.capture import capture_window, read_image
from hs_observer.observer import Observer, ROOT
from hs_observer.policy import Recommender
from hs_observer.panel import diagnostic_image, run_panel
from hs_observer.knowledge import reconstruct
from hs_observer.review import template,apply_review
from hs_observer.pipeline import tracked_report
from hs_observer.tracker import GameStateTracker


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--image',type=Path)
    source.add_argument('--live',action='store_true')
    source.add_argument('--sequence',type=Path,help='Offline screenshot sequence manifest')
    parser.add_argument('--headless',action='store_true',help='One frame, JSON and panel PNG; no GUI')
    parser.add_argument('--interval',type=float,default=2)
    parser.add_argument('--profile',type=Path)
    parser.add_argument('--catalog-store',type=Path,help='Downloaded BG database and artwork indexes (offline)')
    parser.add_argument('--tesseract',default=r'D:\Tesseract\tesseract.exe')
    parser.add_argument('--checkpoint',type=Path,default=ROOT/'hearthstone_ppo_best.pt')
    parser.add_argument('--metadata',type=Path,default=ROOT/'hearthstone_teacher_v2.pt')
    parser.add_argument('--partial-checkpoint',type=Path,help='Separate BC student for partial observations; never uses legacy completeness as its gate')
    parser.add_argument('--output-root',type=Path,default=ROOT/'runs/observer')
    parser.add_argument('--check-model',action='store_true',help='Separate legal-action test on simulator, not screenshot')
    parser.add_argument('--review',type=Path,help='Manual facts bound to exact screenshot pixels; no native masks')
    parser.add_argument('--export-review',action='store_true',help='Save review template in the new headless output directory')
    args=parser.parse_args()
    if args.review and args.live: parser.error('--review jest dozwolone tylko dla zapisanego screenshotu')
    if args.export_review and not args.headless: parser.error('--export-review wymaga --headless')
    if args.sequence:
        if args.review or args.export_review: parser.error('Review sekwencji konfiguruje sie osobno dla kazdej klatki w manifescie')
        from hs_observer.replay import run_sequence
        return run_sequence(args)
    observer=Observer(args.profile,args.tesseract,args.catalog_store)
    recommender=Recommender(args.checkpoint,args.metadata) if not args.partial_checkpoint or args.check_model else None
    partial_agent=None
    if args.partial_checkpoint:
        from partial_agent.inference import PartialRecommender
        partial_agent=PartialRecommender(args.partial_checkpoint)
    model_check=recommender.simulator_smoke() if args.check_model else None
    tracker=GameStateTracker('live' if args.live else 'single_screenshot')
    frame_number=0

    def process():
        nonlocal frame_number
        frame=capture_window() if args.live else read_image(args.image)
        captured_at=datetime.now().astimezone().isoformat()
        state=observer.analyze(frame)
        knowledge=reconstruct(state)
        if args.review: knowledge=apply_review(frame,knowledge,args.review)
        frame_number+=1
        report=tracked_report(frame,state,knowledge,recommender,tracker,captured_at,str(frame_number),
            'live_window' if args.live else str(args.image.resolve()),observer.profile['regions'],observer.profile['reference_size'],partial_agent)
        report['model']['simulator_check']=model_check
        return frame,report

    if args.headless:
        # Unique output directory, existing screenshots/checkpoints never opened for writing.
        output=args.output_root/(datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8])
        output.mkdir(parents=True,exist_ok=False)
        try:
            frame,report=process()
        except Exception as exc:
            report=dict(status='error',error=str(exc),recommendation=dict(status='blocked',action=None),model_check=model_check)
            with (output/'report.json').open('x',encoding='utf-8') as f:
                json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
            print(json.dumps(dict(output=str(output),**report),ensure_ascii=False))
            return 1
        with (output/'report.json').open('x',encoding='utf-8') as f:
            json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
        diagnostic_image(frame,report).save(output/'panel.png')
        if args.export_review:
            with (output/'review_template.json').open('x',encoding='utf-8') as f:
                json.dump(template(frame,report.get('current_observation',report['reconstruction'])),f,ensure_ascii=False,indent=2,allow_nan=False)
        compact={k:v for k,v in report['adapter'].items() if k not in ('missing_feature_names','missing_card_names','provenance')}
        print(json.dumps(dict(output=str(output),fields=report['reconstruction']['fields'],
                              phase=report['reconstruction']['phase'],adapter=compact,
                              recommendation=report['recommendation'],model=report['model']),ensure_ascii=False))
    else:
        run_panel(process,args.live,args.interval)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
