"""Battlegrounds assistant; live input requires an explicit opt-in."""
import argparse
import os
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import uuid
import itertools

import cv2
import numpy as np
import taverngym
from hs_observer.capture import capture_window, read_image, window_still_matches
from hs_observer.ui_intent_validator import MAX_AGE_SECONDS, compare_intents, summarize_intents
from hs_observer.ui_freshness import compare_freeze_frames
from hs_observer.ui_intent_plan import buy_overlay, card_plans, freeze_overlay, freeze_plan
from hs_observer.shop_buy_observer import apply_confirmed_buy_readings, observe_buy, save_crops
from hs_observer.knowledge import reconstruct, known
from hs_observer.legal import visible_actions
from hs_observer.observer import Observer
from hs_observer.panel import diagnostic_image, diagnostic_lines, ranking_html
from hs_observer.pipeline import tracked_report
from hs_observer.tracker import GameStateTracker
from partial_agent.inference import PartialRecommender

ROOT = Path(__file__).resolve().parent
CHECKPOINT = ROOT/'runs/partial_agent/20261101_184721_b0395294/student.pt'


def diagnostic_run(args):
    journal=Journal(args.output_root)
    live_input=bool(getattr(args,'live_input',False))
    try:return _diagnostic_run(args,journal)
    except (KeyboardInterrupt,EOFError):
        journal.event('session_end',input_sent=None if live_input else False,reason='interrupted_during_initialization')
        return journal.path
    except Exception as error:
        journal.event('fatal_error',input_sent=None if live_input else False,error_type=type(error).__name__,message=str(error))
        raise


def _diagnostic_run(args,journal):
    from mouse_controller import MouseController, execute_plan
    from hs_observer.pixel_cache import PixelCache
    mouse = MouseController(dry_run=True)
    live_input=bool(getattr(args,'live_input',False))
    if live_input:
        validate_live_args(args)
    if getattr(args,'power_log',None) and (getattr(args,'image',None) or getattr(args,'images',None) or
            getattr(args,'video_manifest',None) or getattr(args,'replay_session',None)):
        raise ValueError('Biezacy log nie moze potwierdzac aktualnosci archiwalnych obrazow')
    from hs_observer.diagnostic_execution import (
        prepare_diagnostic, overlay, overlay_plan, scene_from_references, summarize_frames,
        rule_sources,
    )
    import pytesseract
    from hs_observer.temporal_vision import TemporalVision
    from hs_observer.live_vision import enrich
    from hs_observer.dynamic_slots import DynamicSlots
    from hs_observer.hand_cards import HandCardVerifier
    from hs_observer.play_validation import check_play
    from hs_observer.client_actions import ClientActionObserver
    from hs_observer.session_guard import ObservationGuard
    from hs_observer.shadow_cycle import ShadowCycle
    shadow = ShadowCycle() if getattr(args, 'shadow_cycle', False) else None
    image_plans = getattr(args, 'offline_ui_plans', False)
    journal.event('session_start',mode='live_input' if live_input else 'diagnostic',input_enabled=live_input)
    # Several OCR subprocesses run concurrently. Avoid multiplying OpenMP
    # workers per subprocess on a six-core CPU. Respect explicit overrides.
    import os
    os.environ.setdefault('OMP_THREAD_LIMIT','1')
    agent=PartialRecommender(args.checkpoint)
    observer=Observer(profile=args.profile or ROOT/'hs_observer/live_profile.json')
    tracker=GameStateTracker(journal.path.name)
    temporal=TemporalVision()
    dynamic_slots=DynamicSlots()
    hand_verifier=HandCardVerifier(getattr(observer,'artwork_matcher',None))
    client_observer=ClientActionObserver(getattr(observer,'reader',None),getattr(observer,'artwork_matcher',None))
    guard=ObservationGuard();consecutive_errors=0
    log_tail=log_bridge=None
    if getattr(args,'power_log',None):
        from hs_observer.live_log import PowerLogTail,LogScreenBridge
        shared_duos=getattr(args,'shared_duos',False)
        log_tail=PowerLogTail(args.power_log,shared_duos=shared_duos)
        log_bridge=LogScreenBridge(profile=observer.profile,shared_duos=shared_duos)
        journal.event('read_only_log_start',path=str(args.power_log),input_enabled=False,
                      startup_backlog_is_fresh=False,shared_duos=shared_duos,full_duos_supported=False)
    from hs_observer.card_motion import CardMotionMemory
    motion_memory=CardMotionMemory(horizon=6,max_gap=5)
    stop_file=getattr(args,'stop_file',None) or journal.path/'STOP'
    live_executor=None
    if live_input:
        from hs_observer.live_execution import LiveExecutionSession
        live_executor=LiveExecutionSession(stop_requested=lambda: Path(stop_file).exists())
    (journal.path/'session.json').write_text(json.dumps(dict(schema_version=2,input_enabled=live_input,
        checkpoint=str(args.checkpoint),checkpoint_sha256=hashlib.sha256(Path(args.checkpoint).read_bytes()).hexdigest(),
        profile=observer.profile,profile_sha256=hashlib.sha256(json.dumps(observer.profile,sort_keys=True).encode()).hexdigest(),
        stop_file=str(stop_file),replay_source=str(getattr(args,'replay_session',None)),
        started_at=now()),ensure_ascii=False,indent=2),encoding='utf-8')
    replay_source=getattr(args,'replay_session',None)
    if replay_source:
        source_manifest=Path(replay_source)/'session.json'
        if source_manifest.is_file():
            saved=json.loads(source_manifest.read_text(encoding='utf-8'))
            current_sha=hashlib.sha256(Path(args.checkpoint).read_bytes()).hexdigest()
            if saved.get('checkpoint_sha256') and saved['checkpoint_sha256']!=current_sha:
                raise ValueError('Checkpoint niezgodny z zapisana sesja; wznowienie analizy zablokowane')
            profile_sha=hashlib.sha256(json.dumps(observer.profile,sort_keys=True).encode()).hexdigest()
            journal.event('replay_configuration',source=str(replay_source),checkpoint_matches=True,
                profile_matches=saved.get('profile_sha256')==profile_sha,restoration='recomputed_from_original_frames_not_hidden_state')
        else:journal.event('replay_configuration',source=str(replay_source),original_manifest='missing_legacy_session',restoration='recomputed_from_original_frames')
    slot_reviews=None
    if getattr(args,'slot_reviews',None):
        from hs_observer.slot_calibration import SlotReviews
        slot_reviews=SlotReviews(args.slot_reviews)
    metadata=json.loads(args.window_metadata.read_text(encoding='utf-8')) if args.window_metadata else None
    images=args.images or ([args.image] if args.image else None)
    video_context={}
    if getattr(args,'video_manifest',None):
        from hs_observer.video_replay import load_video_manifest
        images,video_context=load_video_manifest(args.video_manifest)
        journal.event('video_replay',manifest=str(args.video_manifest),input_enabled=False,
            manifest_sha256=hashlib.sha256(Path(args.video_manifest).read_bytes()).hexdigest())
    frames=len(images) if images else args.frames
    continuous=bool(getattr(args,'continuous',False)) and not images
    duration=getattr(args,'duration',None)
    start=time.monotonic();frames_seen=0
    previous_digest = None
    previous_zones = {}
    (journal.path/'panel.html').write_text('<!doctype html><meta charset="utf-8"><title>Ustawka: diagnostyka bez kliknięć</title><style>body{background:#111;color:white}img{max-width:100%}</style><h3>Diagnostyka — bez kliknięć</h3><p><a href="ranking.html">Pełny ranking 245 akcji i powody odrzucenia</a></p><img id="panel" src="latest_panel.png"><script>setInterval(()=>document.getElementById("panel").src="latest_panel.png?t="+Date.now(),2000)</script>',encoding='utf-8')
    if live_input:
        print('LIVE INPUT: sterowanie wlaczone; Escape podczas gestu, Ctrl+C lub plik STOP zatrzyma sesje.',flush=True)
        (journal.path/'panel.html').write_text((journal.path/'panel.html').read_text(encoding='utf-8').replace('diagnostyka bez kliknięć','live input').replace('Diagnostyka — bez kliknięć','LIVE INPUT — podgląd planów diagnostycznych'),encoding='utf-8')
    else:
        print('DIAGNOSTYKA BEZ KLIKNIEC. Zapis:',journal.path,flush=True)
    def read_scene(frame):
        return client_observer.phase(frame, scene_from_references(frame, observer.profile))

    try:
        for index in (itertools.count() if continuous else range(frames)):
            if Path(stop_file).exists():
                journal.event('emergency_stop',reason='stop_file',input_sent=False);break
            if duration is not None and time.monotonic()-start>=duration: break
            frame_id=f'frame_{index+1:05d}'
            if log_tail:
                polled=log_tail.poll(time.monotonic());log_bridge.ingest(polled['packets'])
            capture_started=time.monotonic()
            if images:
                frame=read_image(images[index]);source=str(images[index])
            else:
                if index==0:
                    print(f'Przechwyt za {args.delay} s. Okno Hearthstone musi byc aktywne.',flush=True)
                    time.sleep(args.delay)
                capture_started=time.monotonic()
                try:
                    frame,metadata=capture_window(with_metadata=True);source='live_window'
                except RuntimeError as error:
                    consecutive_errors+=1
                    journal.event('capture_unavailable',reason=str(error),input_sent=False)
                    if live_executor is not None:
                        live_executor.stop()
                        journal.event('emergency_stop',reason='live_capture_lost',input_sent=False)
                        break
                    if not continuous: raise
                    if consecutive_errors>=getattr(args,'max_errors',5):
                        journal.event('emergency_stop',reason='capture_error_limit',input_sent=False);break
                    time.sleep(max(1,args.interval));continue
            capture_clock=time.monotonic()
            if consecutive_errors:
                # A capture gap breaks consecutive-frame evidence. Restart temporal
                # state while retaining only deterministic pixel/asset caches.
                temporal=TemporalVision()
                dynamic_slots.previous.clear()
                client_observer.previous.clear()
                client_observer.option_art.clear()
                client_observer.last_selection=None
                hand_verifier.slot_history.clear()
                hand_verifier.tier_history.clear()
                hand_verifier.live_references.references.clear()
                motion_memory=CardMotionMemory(horizon=6,max_gap=5)
                tracker=GameStateTracker(journal.path.name)
                guard=ObservationGuard()
                previous_zones.clear()
                previous_digest=None
                journal.event('recognition_gap_reset',errors=consecutive_errors,input_sent=False)
            timings={'image_read' if images else 'capture':capture_clock-capture_started}
            stamp,digest=now(),pixel_hash(frame)
            stage=time.monotonic()
            try:
                scene=read_scene(frame)
                raw=observer.analyze(frame, scene_confirmed=scene is not None,
                    non_play=scene in ('hero_selection','selection','game_over','lobby'))
            except RuntimeError as error:
                consecutive_errors+=1
                cv2.imencode('.png',frame)[1].tofile(str(journal.path/(frame_id+'_failure.png')))
                journal.event('recognition_error',frame_id=frame_id,reason=str(error),image=frame_id+'_failure.png',input_sent=False)
                if not continuous: raise
                if consecutive_errors>=getattr(args,'max_errors',5):
                    journal.event('emergency_stop',reason='recognition_error_limit',input_sent=False);break
                time.sleep(max(1,args.interval));continue
            # Negative scene guard: OCR menu evidence blocks play, never confirms slots.
            try:
                text=pytesseract.image_to_string(cv2.resize(frame,(960,540)),config='--psm 11',timeout=5).casefold() if scene is None else ''
            except RuntimeError as error:
                text='';raw.setdefault('warnings',[]).append('OCR fazy: '+str(error))
            menu=scene=='lobby' or ('ustawka' in text and 'graj' in text and ('klasyfikacja' in text or 'kolekcja' in text))
            non_play_scene=menu or scene in ('hero_selection','selection','game_over')
            if non_play_scene:
                raw['rejected_scene_candidates']={area:raw.get(area,{}).get('candidates',[]) for area in ('shop','board','hand')}
                raw['fields']={key:dict(value=None,status='unknown',reason='Ekran poza zakupami; HUD nie jest wiarygodny') for key in raw['fields']}
                raw['phase']=dict(value=scene if scene in ('hero_selection','selection','game_over') else 'lobby',
                                  status='observed' if scene else 'candidate',reason='Wzorzec ekranu poza zakupami; wymagane osobne sloty wyboru')
                raw['hero']=dict(value=None,status='unknown',reason='Nie potwierdzono wybranego bohatera')
                raw['controls']={}
                for area in ('shop','board','hand'):
                    raw[area]=dict(value=None,status='unknown',candidates=[],reason='Ekran poza zakupami, nie strefa kart meczu')
            raw=enrich(raw,frame,observer.profile,scene)
            if getattr(client_observer,'phase_evidence',None) and scene in ('shopping','hero_selection','combat','selection','game_over'):
                raw['phase'].update(reason='Dwa niezalezne dowody geometrii i tekstu aktualnej sceny',
                                    evidence=[client_observer.phase_evidence])
            raw=temporal.update(raw)
            timings['detection_hud_and_phase']=time.monotonic()-stage
            stage=time.monotonic()
            from hs_observer.card_preview import (
                floating_boxes, inspect_floating_cards, inspect_previews, preview_boxes,
            )
            from hs_observer.capture import crop_region
            zone_digests = {}
            for area in ('shop', 'board', 'hand'):
                if area not in observer.profile['regions']:
                    continue
                try:
                    patch = crop_region(frame, observer.profile['regions'][area],
                                        observer.profile['reference_size'])
                except ValueError:
                    continue
                zone_digests[area] = pixel_hash(patch)
            changes = {area: previous_zones.get(area) != value for area,value in zone_digests.items()}
            frame_changed = previous_digest != digest
            previous_digest, previous_zones = digest, zone_digests
            detections = preview_candidates = floating_candidates = None
            overlay_image = frame
            if scene == 'shopping':
                if abs(frame.shape[1]/frame.shape[0]-16/9) <= .03:
                    detections = dynamic_slots.detect(frame)
                if frame.shape[:2] != (1080,1920):
                    overlay_image = cv2.resize(frame,(1920,1080))
                preview_candidates = preview_boxes(overlay_image)
                floating_candidates = floating_boxes(overlay_image)
            timings['fast_geometry_and_changes'] = time.monotonic()-stage
            stage=time.monotonic()
            previews = inspect_previews(overlay_image,hand_verifier,boxes=preview_candidates) if preview_candidates else []
            shop_boxes = detections['shop']['boxes'] if detections and frame.shape[:2]==(1080,1920) else None
            floating = inspect_floating_cards(overlay_image,hand_verifier,boxes=floating_candidates,
                                              shop_boxes=shop_boxes) if floating_candidates else []
            timings['card_previews_and_motion_detection']=time.monotonic()-stage
            stage=time.monotonic()
            offline_hand = dict(offline_hand_art=hand_verifier.recognize,
                                possible_occlusions=preview_candidates or []) if image_plans else {}
            knowledge,dynamic_report=dynamic_slots.update(frame,reconstruct(raw),observer.profile,
                occlusions=[p['bbox'] for p in previews+floating],unassigned_cards=bool(floating),
                detections=detections, **offline_hand)
            knowledge['transient_card_candidates']=floating
            knowledge['shop_overlay_candidates'] = [box for box in (preview_candidates or [])
                if box[1] < 494 and box[1]+box[3] > 304 and box[0] < 1520 and box[0]+box[2] > 400]
            slot_review=dict(applied=False,reason='Domyslnie geometria dynamiczna, bez hashy screenshotow')
            if slot_reviews:knowledge,slot_review=slot_reviews.apply(frame,knowledge)
            timings['detection_slots']=time.monotonic()-stage
            frame_video=video_context.get(str(Path(source).resolve())) if images else None
            reference_context=dict(clock=frame_video['video_seconds'] if frame_video else capture_clock,
                source=frame_video['video_source'] if frame_video else journal.path.name,frame_id=frame_id)
            stage=time.monotonic()
            card_areas = getattr(args,'card_zones',('hand','shop','board'))
            if shadow is not None and scene != 'shopping':
                card_areas = ()
            knowledge,card_reports=hand_verifier.update_all(frame,knowledge,observer.profile,
                card_areas,frame_context=reference_context)
            timings['card_recognition']=time.monotonic()-stage
            hand_card_report=next((r for r in card_reports if r['area']=='hand' and r['slot']==0),
                dict(slot=0,status='unknown',reason='Brak potwierdzonego slotu reki 0'))
            stage=time.monotonic()
            if image_plans:
                knowledge,client_action_report=client_observer.update(
                    frame,knowledge,observer.profile,offline_spell_art=hand_verifier.recognize)
            else:
                knowledge,client_action_report=client_observer.update(frame,knowledge,observer.profile)
            timings['client_ui_validation']=time.monotonic()-stage
            stage=time.monotonic()
            report=tracked_report(frame,raw,knowledge,None,tracker,stamp,frame_id,source,
                                  observer.profile['regions'],observer.profile['reference_size'],agent,timings=timings)
            timings['tracking_and_encoding']=max(0,time.monotonic()-stage
                -timings.get('ai_inference',0)-timings.get('ai_validation_and_ranking',0))
            report['slot_review']=slot_review
            report['dynamic_slots']=dynamic_report
            report['hand_card_analysis']=hand_card_report
            report['card_analysis']=card_reports
            report['card_previews']=previews
            if image_plans:
                report['possible_preview_boxes'] = preview_candidates or []
            report['floating_cards']=floating
            report['visual_passes'] = dict(frame_changed=frame_changed,zones_changed=changes,
                preview_candidates=len(preview_candidates or []),floating_candidates=len(floating_candidates or []),
                reuse_scope='exact_crop_pixels_and_recognition_parameters')
            sightings=[dict(family_id=p['family_id'],area=area,bbox=p['bbox'],frame=frame_id,status='uncertain')
                       for area,items in [('preview',previews),('floating',floating)] for p in items]
            sightings.extend(dict(family_id=c['family']['value'],area=area,bbox=c['bbox'],frame=frame_id,status='uncertain')
                for area,z in knowledge.get('zones',{}).items() for c in z.get('cards',[]) if c.get('family',{}).get('value'))
            video=video_context.get(str(Path(source).resolve())) if images else None
            observation_clock=video['video_seconds'] if video else capture_clock
            report['card_motion']=motion_memory.update(sightings,observation_clock,video['video_source'] if video else journal.path.name,scene)
            report['card_motion']['clock_scope']='relative_video_time' if video else 'analysis_monotonic_time_not_video_capture_time' if images else 'capture_monotonic_time'
            if video:report['video_observation']=video
            report['client_actions']=client_action_report
            report['scene_analysis']=getattr(client_observer,'phase_result',{})
            report['requested_play_validation']=check_play(report['reconstruction'],52)
            from hs_observer.card_preflight import card_preflights
            report['card_action_preflight']=card_preflights(report['current_observation'])
            report['frame_age_seconds']=time.monotonic()-capture_clock
            report['live_frame']=source=='live_window'
            report['session_guard']=guard.update(report['reconstruction'],report.get('move_report',{}).get('selection',{}),digest,observation_clock if video else time.monotonic())
            if log_tail:
                log_clock=time.monotonic()
                polled=log_tail.poll(log_clock);log_bridge.ingest(polled['packets'])
                view=log_tail.current(log_clock,capture_started)
                report['log_bridge']=log_bridge.update(report['current_observation'],view,agent,log_clock,
                    capture_started,(frame.shape[1],frame.shape[0]),bool(tracker.conflicts),digest,metadata)
                report['log_bridge']['tail']={k:v for k,v in polled.items() if k!='packets'}
                report['log_bridge']['freshness']={k:v for k,v in view.items() if k!='packet'}
                journal.event('read_only_log_diagnostic',frame_id=frame_id,diagnostic=report['log_bridge'],input_sent=False)
            if menu:
                report['recommendation']=dict(status='blocked',action=None,agent='partial_bc_v1',
                    reason='Menu Ustawki: brak aktywnej partii; wykonanie zablokowane')
            elif scene in ('hero_selection','selection'):
                if scene == 'hero_selection':
                    from hs_observer.live_execution import hero_accept_preview, hero_option_plan
                    report['hero_option_plan'] = hero_option_plan(
                        report, frame_id, hashlib.sha256(frame.tobytes()).hexdigest(),
                        metadata, observer.profile, frame.shape)
                    report['hero_accept_plan'] = hero_accept_preview(
                        report, frame_id, report['hero_option_plan']['frame_token'], metadata,
                        observer.profile, frame.shape, stopped=Path(stop_file).exists())

                selected=report.get('move_report',{}).get('selection',{}).get('selected')
                report['recommendation']=dict(status='blocked',action=None,agent='partial_bc_v1',
                    reason='Osobny plan wyboru portretu UI. Akceptacja niepotwierdzona.' if report.get('hero_option_plan',{}).get('status')=='planned' else
                    'Niepotwierdzony skutek opcji wyboru' if selected else
                    'Ekran wyboru: brak potwierdzonych opcji, blokad lub mapowania Choose na sloty klienta')
            stage=time.monotonic()
            report['frame_age_seconds']=stage-capture_clock
            diagnostic=prepare_diagnostic(report,frame,observer.profile,frame_id,digest,stage,metadata)
            timings['plan_validation']=time.monotonic()-stage
            report['frame_age_seconds']=time.monotonic()-capture_clock
            stale=report['live_frame'] and report['frame_age_seconds']>MAX_AGE_SECONDS
            if stale:
                reason='Obraz starszy niz 7 sekund po analizie; wymagany nowy aktualny odczyt'
                if reason not in diagnostic['reasons']:
                    diagnostic['reasons'].append(reason)
                diagnostic.update(executor_gate_passed=False,status='blocked')
            report['freshness']=dict(stale=stale, max_live_age_seconds=MAX_AGE_SECONDS,
                next_observation='recapture_without_interval' if stale else 'normal_cadence')
            report['timings_seconds']=timings
            caches = dict(hud_ocr=getattr(getattr(observer, 'reader', None), 'ocr_cache', None),
                          phase_ocr=client_observer.scene_reader.ocr_cache,
                          artwork=hand_verifier.artwork_cache, geometry=dynamic_slots.geometry_cache)
            report['recognition_cache'] = {name: cache.stats() for name, cache in caches.items()
                                           if isinstance(cache, PixelCache)}
            report['rule_sources']=rule_sources(report['current_observation'])
            diagnostic['overlay_plan'] = overlay_plan(diagnostic, frame.shape[1], frame.shape[0])
            if live_input:diagnostic['live_mode']=True
            report['execution_diagnostic']=diagnostic
            report['capture_metadata'] = metadata
            target = diagnostic['anticipated_target']
            mouse_trace = dict(mode='DRY_RUN', status='blocked', input_sent=False,
                recognition=dict(phase=knowledge.get('phase'), source=source),
                decision=report['recommendation'], plan=target.get('plan'),
                command=None, reasons=diagnostic['reasons'])
            if diagnostic['executor_gate_passed'] and shadow is None and not image_plans:
                try:
                    mouse_trace['command'] = execute_plan(
                        mouse, target['plan'], bounds=(frame.shape[1], frame.shape[0]))
                    mouse_trace['status'] = 'planned'
                except (ValueError, RuntimeError) as error:
                    mouse_trace['reasons'] = [str(error)]
            report['mouse_trace'] = mouse_trace
            stage = time.monotonic()
            buy_observation = observe_buy(
                frame, report['current_observation'], observer.profile, frame_id, metadata,
                getattr(observer, 'reader', None), candidates=preview_candidates if scene == 'shopping' else [],
                recognized_previews=[item['bbox'] for item in previews])
            report['shop_buy_observation'] = buy_observation
            timings['shop_buy_observation'] = time.monotonic()-stage
            ui_report = report
            if any(row['price']['status'] == 'confirmed' or row['availability']['status'] == 'confirmed'
                   for row in buy_observation['rows']):
                from copy import deepcopy
                ui_report = {**report, 'current_observation': deepcopy(report['current_observation'])}
                apply_confirmed_buy_readings(ui_report['current_observation'], buy_observation)
            live = report['live_frame']
            recheck = recheck_clock = None
            if (live and metadata and time.monotonic()-capture_clock > MAX_AGE_SECONDS
                    and not Path(stop_file).exists()):
                started = time.monotonic()
                try:
                    fresh_frame, fresh_metadata = capture_window(with_metadata=True)
                    recheck_clock = time.monotonic()
                    recheck = compare_freeze_frames(frame, fresh_frame, observer.profile, metadata,
                                                   fresh_metadata, recheck_clock-capture_clock)
                except (RuntimeError, OSError) as error:
                    recheck = dict(status='unknown', intent='freeze', confirmed_regions=[],
                                   reasons=['recheck_capture_unavailable'], detail=str(error))
                timings['ui_freshness_recheck'] = time.monotonic()-started
            same_window = window_still_matches(metadata) if live else None
            checked_at = time.monotonic()
            report['ui_intent_validation'] = ui_report['ui_intent_validation'] = compare_intents(
                ui_report, frame, observer.profile, frame_id, metadata,
                age_seconds=checked_at-capture_clock if live else None,
                window_current=same_window, archived=not live, stopped=Path(stop_file).exists(),
                recheck=recheck, recheck_age=checked_at-recheck_clock if recheck_clock else None,
                image_only=image_plans)
            report['legacy_plan'] = diagnostic
            plan_window = window_still_matches(metadata) if live and same_window is True else same_window
            plan_clock = time.monotonic()
            plan_stopped = Path(stop_file).exists()
            validation_clock=time.monotonic()
            ui_plan = freeze_plan(
                report, frame, observer.profile, frame_id,
                window_current=plan_window, stopped=plan_stopped,
                source_age=plan_clock-capture_clock if live else None,
                recheck_age=plan_clock-recheck_clock if recheck_clock is not None else None,
                recheck_frame=fresh_frame if recheck_clock is not None else None, image_only=image_plans)
            report['ui_intent_plan'] = ui_plan
            ui_card_plans = card_plans(
                ui_report, frame, observer.profile, frame_id, window_current=plan_window,
                stopped=plan_stopped, source_age=plan_clock-capture_clock if live else None,
                image_only=image_plans)
            timings['ui_plan_construction']=time.monotonic()-validation_clock
            report['analysis_to_ui_plans_seconds']=time.monotonic()-capture_clock
            report['ui_buy_intent_plans'] = [p for p in ui_card_plans if p['intent'] == 'buy']
            report['ui_play_sell_intent_plans'] = [p for p in ui_card_plans if p['intent'] != 'buy']
            if image_plans:
                from hs_observer.shadow_cycle import offline_choice, offline_control_plans
                report['offline_control_plans'] = [] if plan_stopped else offline_control_plans(
                    report, frame_id, frame.shape, observer.profile)
                report['offline_decision'] = offline_choice(report, frame_id, plan_stopped)
                journal.event('offline_decision', frame_id=frame_id, **report['offline_decision'])
            if getattr(args, 'save_plan_overlays', False):
                save_crops(frame, buy_observation, journal.path)
                for plan in ui_card_plans:
                    if plan['target']:
                        plan['overlay'] = f"{frame_id}_ui_{plan['intent']}_{plan['action']}_plan.png"
                        cv2.imencode('.png', buy_overlay(frame, plan))[1].tofile(
                            str(journal.path/plan['overlay']))
                if image_plans:
                    for intent in report['ui_intent_validation']['intents']:
                        if (intent['intent'] == 'buy' and intent['status'] == 'unknown'
                                and intent.get('affordability') == 'sufficient' and intent['coordinates']):
                            name = f"{frame_id}_ui_buy_{intent['slot']}_unverified_route.png"
                            route = dict(**intent['coordinates'], cost=intent['cost'], gold=intent['gold'])
                            cv2.imencode('.png', buy_overlay(frame, dict(intent, target=route)))[1].tofile(
                                str(journal.path/name))
                            intent['unverified_route_overlay'] = name
            if ui_plan['target'] and getattr(args, 'save_plan_overlays', False):
                ui_plan['overlay'] = frame_id+'_ui_freeze_plan.png'
                background = fresh_frame if ui_plan['target']['frame_kind'] == 'recheck' else frame
                cv2.imencode('.png', freeze_overlay(background, ui_plan))[1].tofile(
                    str(journal.path/ui_plan['overlay']))
            if shadow is not None:
                report['shadow_cycle'] = shadow.update(
                    {**report, 'current_observation': ui_report['current_observation']},
                    frame_id, digest, window_current=plan_window, stopped=plan_stopped)
                journal.event('shadow_cycle', frame_id=frame_id, **report['shadow_cycle'])
            live_result=None
            if live_executor is not None:
                if duration is not None and time.monotonic()-start >= duration:
                    live_executor.stop()
                    journal.event('emergency_stop', reason='duration_expired', input_sent=False)
                    break
                live_result=live_executor.step(
                    {**report, 'current_observation': ui_report['current_observation']},
                    frame_id, digest, hashlib.sha256(frame.tobytes()).hexdigest(), capture_clock,
                    before_input=lambda attempt: journal.event('live_input_attempt', **attempt))
                report['live_execution']=live_result
                journal.event('live_execution',frame_id=frame_id,**live_result)
                print('LIVE INPUT:',live_result,flush=True)
            if recheck_clock is not None:
                cv2.imencode('.png', fresh_frame)[1].tofile(str(journal.path/(frame_id+'_recheck.png')))
            journal.event('mouse_dry_run',frame_id=frame_id,**mouse_trace)
            journal.event('diagnostic_frame',frame_id=frame_id,pixel_sha256=digest,report=report)
            (journal.path/(frame_id+'_report.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            cv2.imencode('.png',frame)[1].tofile(str(journal.path/(frame_id+'.png')))
            annotated = overlay(frame, diagnostic)
            if getattr(args, 'save_plan_overlays', False):
                cv2.imencode('.png', annotated)[1].tofile(str(journal.path/(frame_id+'_plan.png')))
            panel=diagnostic_image(annotated,report)
            panel.save(journal.path/(frame_id+'_panel.png'))
            panel.save(journal.path/'latest_panel.tmp.png');(journal.path/'latest_panel.tmp.png').replace(journal.path/'latest_panel.png')
            (journal.path/'latest.json').write_text(json.dumps(report,ensure_ascii=False),encoding='utf-8')
            (journal.path/'ranking.html').write_text(ranking_html(report),encoding='utf-8')
            failed=[]
            if not known(report['reconstruction']['phase']): failed.append(dict(path='phase',reason='Brak potwierdzonej fazy'))
            if scene=='shopping':
                for name in ('gold','armor','tavern'):
                    reading=report['reconstruction']['fields'].get(name,{})
                    if not known(reading):
                        failed.append(dict(path='fields.'+name,reason=reading.get('reason','Nieznane pole')))
                        if name in observer.profile['regions']:
                            from hs_observer.capture import crop_region
                            crop=crop_region(frame,observer.profile['regions'][name],observer.profile['reference_size'])
                            cv2.imencode('.png',crop)[1].tofile(str(journal.path/(frame_id+'_failure_'+name+'.png')))
            for row in diagnostic['slots']:
                if row['status']!='confirmed': failed.append(dict(path=row['area']+'.slot',reason=row.get('reason','Nieznany slot')))
            for area,reading in dynamic_report.get('areas',{}).items():
                if not reading['complete']:
                    failed.append(dict(path=area+'.complete',reason=reading['reason']))
                    from hs_observer.capture import crop_region
                    crop=crop_region(frame,observer.profile['regions'][area],observer.profile['reference_size'])
                    cv2.imencode('.png',crop)[1].tofile(str(journal.path/(frame_id+'_failure_'+area+'.png')))
            if failed: journal.event('recognition_failure',frame_id=frame_id,image=frame_id+'.png',failures=failed)
            frames_seen+=1
            consecutive_errors=0
            print('Kalibracja:',diagnostic['calibration'],flush=True)
            for row in diagnostic['slots']:
                print('Slot:',json.dumps(row,ensure_ascii=False),flush=True)
            print('Ruch:',report['recommendation'],flush=True)
            if log_tail:
                bridge_report=report['log_bridge']
                print('Log + ekran (BEZ WEJSCIA):',bridge_report['status'],bridge_report['reason'],
                    bridge_report['selected'],flush=True)
            print('Karta reki 0:',hand_card_report,flush=True)
            print('Sprawdzenie Play(0,6):',report['requested_play_validation'],flush=True)
            print('Propozycja BC (NIEZWERYFIKOWANA):',report.get('move_report',{}).get('raw_proposal'),flush=True)
            selection=report.get('move_report',{}).get('selection',{})
            print('Wybor z calego rankingu:',selection.get('selected'),selection.get('reason'),flush=True)
            print('AI wsrod potwierdzonych zachowan UI:',report.get('move_report',{}).get('verified_ui_subset_proposal'),flush=True)
            print('Cel:',diagnostic['anticipated_target'],flush=True)
            print('Dostepne cele UI:',diagnostic['legal_ui_targets'],flush=True)
            print('Wykonawca:',diagnostic['status'],'; '.join(diagnostic['reasons']),flush=True)
            if live_result is not None and live_result['stop']:break
            if live_executor is None and report['session_guard']['status']=='complete':break
            if not images and not stale and (continuous or index+1<frames): time.sleep(args.interval)
        journal.event('session_end',input_sent=None if live_input else False,frames=frames_seen,
                      live_execution=live_executor.summary() if live_executor else None)
    except (KeyboardInterrupt,EOFError):
        journal.event('session_end',input_sent=None if live_input else False,reason='interrupted')
    except Exception as error:
        journal.event('error',input_sent=None if live_input else False,error_type=type(error).__name__,message=str(error))
        raise
    finally:
        mouse.emergency_stop()
        if live_executor is not None:live_executor.stop()
        with (journal.path/'events.jsonl').open(encoding='utf-8') as stream:
            summary = summarize_frames(json.loads(line) for line in stream)
        with (journal.path/'events.jsonl').open(encoding='utf-8') as stream:
            summary['ui_intent_validation'] = summarize_intents(
                event['report']['ui_intent_validation'] for event in map(json.loads, stream)
                if event['event'] == 'diagnostic_frame')
        if shadow is not None:
            summary['shadow_cycle'] = shadow.summary()
        if live_executor is not None:
            summary['live_execution']=live_executor.summary()
            summary['input_enabled']=True
            summary['input_sent']=True if live_executor.submitted else None if live_executor.attempted else False
        (journal.path/'summary.json').write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
        print('LIVE INPUT summary:' if live_input else 'DRY_RUN summary:', journal.path/'summary.json', flush=True)
    return journal.path


def now():
    return datetime.now(timezone.utc).isoformat()


def pixel_hash(frame):
    return hashlib.sha256(str(frame.shape).encode()+frame.tobytes()).hexdigest()


class Journal:
    def __init__(self, root):
        self.path = Path(root)/(datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8])
        self.path.mkdir(parents=True, exist_ok=False)

    def event(self, kind, **data):
        with (self.path/'events.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(timestamp=now(), event=kind, **data), ensure_ascii=False)+'\n')


class HumanGate:
    """One-use evidence for a subset of actions, never a complete/oracle mask.

    The operator must inspect current client legality AND positional semantics.
    This is independent evidence, not an assertion of simulator/client parity.
    """
    def __init__(self, frame_id, digest, actions, monotonic=None):
        if not actions or any(type(a) is not int or not 0 <= a < 245 for a in actions):
            raise ValueError('Podaj niepusta liste indeksow 0..244')
        self.frame_id, self.digest = frame_id, digest
        self.actions = sorted(set(actions))
        self.created = time.monotonic() if monotonic is None else monotonic
        self.used = False

    def choose(self, agent, state, history, frame_id, digest, conflicts=False, monotonic=None):
        current = time.monotonic() if monotonic is None else monotonic
        if self.used or frame_id != self.frame_id or digest != self.digest or current-self.created > 20:
            raise ValueError('Potwierdzenie wygaslo; wymagana nowa klatka i kontrola ruchow')
        self.used = True
        if conflicts:
            raise ValueError('Sprzecznosci trackera; rekomendacja zablokowana')
        # Human evidence can resolve unknown legality, never contradict known facts.
        visible = visible_actions(state)['values']
        if any(visible[a] == 0 for a in self.actions):
            raise ValueError('Ruch sprzeczny z potwierdzona obserwacja')
        version = state.get('client_version', {})
        if known(version) and version['value'] != agent.contract['client_version']:
            raise ValueError('Potwierdzona niezgodnosc wersji; wymagane sprawdzenie mapowania')
        scores = agent.logits(history).detach().cpu().numpy()
        if scores.shape != (245,) or not np.isfinite(scores).all():
            raise ValueError('Nieprawidlowe wyjscie modelu')
        action = max(self.actions, key=lambda a: float(scores[a]))
        return dict(status='ready', action=action, name=taverngym.action_name(action),
                    agent='partial_bc_v1', legality_source='human_verified_subset',
                    confirmed_actions=self.actions, full_mask_known=False,
                    frame_id=frame_id, pixel_sha256=digest,
                    reason='Czlowiek potwierdzil legalnosc i znaczenie slotow; wykonanie reczne')


def action_help():
    print('Indeksy OD ZERA, od lewej. Musisz sprawdzic aktualny koszt, cel, miejsce i dostepnosc.')
    print('0 koniec tury; 1 odswiez; 2 zamroz/odmroz; 3 ulepsz; 4/5 moc; 7 anuluj;')
    print('EndTurn w kliencie oznacza czekanie do konca zakupow; nie klikaj licznika czasu.')
    print('8+s kup slot sklepu s; 16+b sprzedaj slot planszy b; 30+c wybor opcji c;')
    print('46+8*h+p zagraj reke h na pozycje p; pozostale: pelna lista w actions.json.')
    print('Zagranie wymagajace celu: wykonaj recznie rowniez wybor celu; model nie wskazuje go tutaj.')


def run(args, ask=input):
    journal = Journal(args.output_root)
    print('Zapis sesji:', journal.path)
    journal.event('session_start', mode='offline_image' if args.image else 'live_manual',
                  automation=False, checkpoint=str(args.checkpoint),
                  scripted_operator=bool(getattr(args, 'smoke_test', False)),
                  policy='No Blizzard authorization for automated control established')
    try:
        agent = PartialRecommender(args.checkpoint)
        observer = Observer(profile=args.profile)
        tracker = GameStateTracker(journal.path.name)
        actions = {str(i): taverngym.action_name(i) for i in range(245)}
        (journal.path/'actions.json').write_text(json.dumps(actions, indent=2), encoding='utf-8')
        journal.event('model_loaded', sha256=hashlib.sha256(Path(args.checkpoint).read_bytes()).hexdigest())
        action_help()
        index = 0
        while True:
            command = ask('Enter = nowa klatka; koniec MIEJSCE = zakonczony mecz; q = przerwij: ').strip()
            if command == 'q':
                journal.event('session_end', completed_match=False, reason='operator_quit'); break
            if command.startswith('koniec '):
                place = int(command.split()[1])
                if not 1 <= place <= 8: raise ValueError('Miejsce musi byc 1..8')
                journal.event('session_end', completed_match=True, placement=place,
                              outcome_source='operator_report', real_match_verified=False); break
            index += 1
            frame_id = f'frame_{index:05d}'
            try:
                if args.image:
                    frame = read_image(args.image)
                else:
                    print(f'Przelacz na widoczne okno Hearthstone. Przechwyt za {args.delay} s.', flush=True)
                    for _ in range(args.delay): time.sleep(1)
                    frame = capture_window()
                    print('Klatka pobrana. Wroc do terminala.', flush=True)
                stamp, digest = now(), pixel_hash(frame)
                cv2.imencode('.png', frame)[1].tofile(str(journal.path/(frame_id+'.png')))
                raw = observer.analyze(frame)
                report = tracked_report(frame, raw, reconstruct(raw), None, tracker, stamp,
                                        frame_id, str(args.image or 'live_window'),
                                        observer.profile['regions'], observer.profile['reference_size'], agent)
                journal.event('observation', frame_id=frame_id, pixel_sha256=digest, report=report)
                (journal.path/(frame_id+'_report.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
                print('\n'.join(diagnostic_lines(report)))
                diagnostic_image(frame, report).save(journal.path/(frame_id+'_panel.png'))
                print('Lista dotyczy tylko tej klatki. Jesli ekran sie zmienil, wybierz nowa klatke.')
                text = ask('Potwierdzone TERAZ legalne indeksy (np. 0,1,8); Enter = brak pewnosci: ').strip()
                if not text:
                    journal.event('decision_blocked', frame_id=frame_id, reason='operator_no_legal_proof'); continue
                candidates = [int(v.strip()) for v in text.split(',')]
                # Display exact semantics BEFORE accepting the evidence.
                gate = HumanGate(frame_id, digest, candidates)
                for a in gate.actions: print(a, actions[str(a)])
                confirmation = ask('Czy te ruchy i sloty sa poprawne na NIEZMIENIONYM ekranie? Wpisz TAK: ').strip()
                journal.event('human_legal_evidence', frame_id=frame_id, pixel_sha256=digest,
                              actions=gate.actions, accepted=confirmation=='TAK', source='operator')
                if confirmation != 'TAK': continue
                result = gate.choose(agent, report['reconstruction'], tracker.partial_policy_history,
                                     frame_id, digest, bool(tracker.conflicts))
                result['evidence_test_only'] = bool(getattr(args, 'smoke_test', False))
                journal.event('decision', **result)
                report['recommendation'] = result
                (journal.path/(frame_id+'_report.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
                diagnostic_image(frame, report).save(journal.path/(frame_id+'_decision.png'))
                print('AI:', result['action'], result['name'], '| Wykonaj RECZNIE tylko jesli nadal legalne.')
                outcome = ask('Po recznym wykonaniu wpisz wykonano; inaczej odrzucono: ').strip()
                journal.event('operator_outcome', frame_id=frame_id, action=result['action'],
                              outcome=outcome, execution_verified=False)
            except Exception as error:
                journal.event('error', frame_id=frame_id, error_type=type(error).__name__, message=str(error))
                print('BLOKADA:', error)
    except (KeyboardInterrupt, EOFError):
        journal.event('session_end', completed_match=False, reason='interrupted')
    except Exception as error:
        journal.event('fatal_error', error_type=type(error).__name__, message=str(error))
        raise
    return journal.path


def validate_live_args(args):
    if (getattr(args,'mode','diagnostic') != 'diagnostic'
            or any(getattr(args, name, None) for name in (
                'image','images','video_manifest','replay_session','mock_match',
                'smoke_test','offline_ui_plans','shadow_cycle','window_metadata',
                'slot_reviews','shared_duos'))):
        raise ValueError('--live-input requires live solo observer, not replay, mock, manual or shadow mode')
    if os.name != 'nt':
        raise ValueError('--live-input requires Windows')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, help='Offline: bez przechwytywania gry')
    parser.add_argument('--power-log',type=Path,help='Opcjonalny, istniejacy Power.log: odczyt przyrostowy w diagnostyce live; bez zmian konfiguracji i bez wejscia')
    parser.add_argument('--shared-duos',action='store_true',help='Tylko wspolne wlasne akcje w diagnostyce logowej Duetow; bez przekazywania i pelnego kontraktu Duetow')
    parser.add_argument('--images',type=Path,nargs='+',help='Sekwencja zapisanych klatek w jednej sesji trackera')
    parser.add_argument('--video-manifest',type=Path,help='Offline: manifest extract_match_video.py z zegarem nagrania')
    parser.add_argument('--mock-match',action='store_true',help='Istniejacy BC+GRU i wykonawca na jawnych atrapach; bez klienta gry')
    parser.add_argument('--replay-session',type=Path,help='Odbuduj analize i pamiec z oryginalnych klatek sesji; zapis do nowego katalogu')
    parser.add_argument('--stop-file',type=Path,help='Istnienie pliku awaryjnie zatrzymuje diagnostyke; domyslnie STOP w katalogu nowej sesji')
    parser.add_argument('--max-errors',type=int,default=5,help='Limit kolejnych bledow przechwytywania/rozpoznawania')
    parser.add_argument('--card-zones',nargs='+',choices=['hand','shop','board'],default=['hand','shop','board'],help='Strefy dokladnej identyfikacji; geometria zawsze jest analizowana we wszystkich strefach')
    parser.add_argument('--mode',choices=['diagnostic','manual'],default='diagnostic',help='Domyslnie diagnostyka bez wejscia; manual zachowuje poprzedni asystent')
    parser.add_argument('--live-input', action='store_true',
                        help='Jawnie wlacz fizyczne wejscie dla potwierdzonych planow w aktywnym oknie; tryb eksperymentalny')
    parser.add_argument('--shadow-cycle', action='store_true',
                        help='Pelny ranking BC i cykl planowania oraz weryfikacji, bez transportu myszy')
    parser.add_argument('--offline-ui-plans', action='store_true',
                        help='Plany w pikselach zapisanego obrazu, bez powiazania z oknem Windows')
    parser.add_argument('--window-metadata',type=Path,help='Metadane zrzutu okna dla obrazu offline')
    parser.add_argument('--slot-reviews',type=Path,help='Sprawdzone sloty dla dokladnych pikseli zapisanych klatek')
    parser.add_argument('--frames',type=int,default=1,help='Liczba klatek diagnostyki live')
    parser.add_argument('--save-plan-overlays', action='store_true',
                        help='Zapisuj osobne obrazy z punktami i trasami planow DRY_RUN')
    parser.add_argument('--continuous',action='store_true',help='Diagnostyka do Ctrl+C lub limitu --duration; bez klikniec')
    parser.add_argument('--duration',type=float,help='Maksymalna dlugosc diagnostyki w sekundach')
    parser.add_argument('--interval',type=float,default=1)
    parser.add_argument('--smoke-test', action='store_true', help='Tylko offline: zapisany screen i symulowane potwierdzenie operatora')
    parser.add_argument('--profile', type=Path)
    parser.add_argument('--checkpoint', type=Path, default=CHECKPOINT)
    parser.add_argument('--delay', type=int, default=5)
    parser.add_argument('--output-root', type=Path, default=ROOT/'runs/first_match')
    args = parser.parse_args()
    if args.live_input:
        try:validate_live_args(args)
        except ValueError as error:parser.error(str(error))
    if args.offline_ui_plans and (args.mode != 'diagnostic' or args.shadow_cycle or args.mock_match
                                 or args.smoke_test or not (args.image or args.images or args.replay_session
                                                            or args.video_manifest)):
        parser.error('--offline-ui-plans wymaga zapisanego obrazu lub sekwencji i trybu diagnostic')
    if args.shadow_cycle and (args.mode != 'diagnostic' or args.mock_match or args.smoke_test):
        parser.error('--shadow-cycle wymaga obserwatora diagnostycznego')
    if args.shared_duos and not args.power_log:
        parser.error('--shared-duos wymaga --power-log; nie potwierdza regul Duetow z samego obrazu')
    if args.power_log and (args.mode!='diagnostic' or args.image or args.images or args.video_manifest or args.replay_session or args.mock_match or args.smoke_test):
        parser.error('--power-log wymaga diagnostyki live; archiwalne obrazy nie maja biezacego zegara przechwytywania')
    if args.mock_match:
        if args.image or args.images or args.video_manifest or args.replay_session or args.continuous or args.smoke_test or args.mode!='diagnostic':
            parser.error('--mock-match wymaga osobnego uruchomienia offline')
        from hs_observer.model_executor import save_mock_match
        save_mock_match(args.checkpoint,args.output_root)
        return
    if args.video_manifest:
        if args.image or args.images or args.replay_session or args.continuous or args.smoke_test or args.mode!='diagnostic':
            parser.error('--video-manifest wymaga osobnej diagnostyki offline')
        from hs_observer.video_replay import load_video_manifest
        try:args.images,_=load_video_manifest(args.video_manifest)
        except (OSError,ValueError,KeyError,TypeError) as error:parser.error(str(error))
    if args.max_errors<1:parser.error('--max-errors musi byc dodatnie')
    if args.replay_session:
        if args.image or args.images or args.mode!='diagnostic':parser.error('--replay-session wymaga diagnostyki i jest rozlaczne z --image/--images')
        from hs_observer.session_guard import replay_images
        try:args.images=replay_images(args.replay_session)
        except ValueError as error:parser.error(str(error))
    if not 0 <= args.delay <= 60: parser.error('--delay musi byc 0..60')
    if args.frames<1 or not np.isfinite(args.interval) or args.interval<0: parser.error('Nieprawidlowa liczba klatek lub interwal')
    if args.duration is not None and (not np.isfinite(args.duration) or args.duration<=0): parser.error('--duration musi byc dodatnie')
    if args.continuous and args.mode!='diagnostic': parser.error('--continuous wymaga --mode diagnostic')
    if args.slot_reviews and not (args.image or args.images): parser.error('--slot-reviews jest wylacznie archiwalnym trybem offline')
    if args.image and args.images: parser.error('--image i --images sa rozlaczne')
    if args.smoke_test:
        args.image = args.image or ROOT/'vision_data/hearthstone_screen.png'
        print('TEST OFFLINE. Potwierdzenia sa syntetyczne; to nie jest rozegrana partia.')
        commands = iter(['', '0,1', 'TAK', 'odrzucono', 'q'])
        run(args, ask=lambda _: next(commands))
    elif args.mode=='diagnostic':
        # Tesseract workers already run in parallel across independent HUD crops.
        os.environ.setdefault('OMP_THREAD_LIMIT', '1')
        diagnostic_run(args)
    else:
        if args.images: parser.error('--images wymaga --mode diagnostic')
        run(args)


if __name__ == '__main__':
    main()

