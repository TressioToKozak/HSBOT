"""Frame-bound geometry and the real action gate, with no mouse transport."""
import math
from collections import Counter
from statistics import median
import cv2
from .knowledge import known
from .timing import MAX_AGE_SECONDS
from .action_execution import ActionTransaction
from .legal import visible_actions

CANONICAL = {'shop':(1059,242), 'board':(1059,249), 'hand':(1059,150)}


def scene_from_references(frame, profile):
    from .capture import read_image,crop_region
    from .observer import strict_match,ROOT
    for reference in profile.get('scene_references',[]):
        try:
            image=read_image(ROOT/reference['image'])
            anchors=reference['anchors']
            if not anchors: continue
            matched=all(strict_match(crop_region(frame,rect,profile['reference_size']),
                [(reference['phase'],crop_region(image,rect,profile['reference_size']))],max_error=reference.get('max_error',2))['value']==reference['phase'] for rect in anchors)
            if matched: return reference['phase']
        except (OSError,ValueError,KeyError): continue
    return None


def finite(values):
    return all(type(v) in (int,float) and math.isfinite(v) for v in values)


class Calibration:
    def __init__(self, frame_shape, profile, metadata=None):
        self.height,self.width = frame_shape[:2]
        rw,rh = profile['reference_size']
        self.scale = [self.width/rw,self.height/rh]
        self.reasons=[]
        if abs(self.width/self.height-rw/rh) > .03:
            self.reasons.append('Proporcje obrazu nie pasuja do profilu')
        self.origin=None
        self.logical_scale=None
        if metadata:
            shot=metadata.get('screenshot',{})
            w,h=shot.get('width'),shot.get('height')
            x,y=shot.get('originX'),shot.get('originY')
            if finite([w,h,x,y]) and w>0 and h>0:
                self.origin=[x,y];self.logical_scale=[self.width/w,self.height/h]
                if abs(self.width/self.height-w/h)>.03:
                    self.reasons.append('Metadane okna maja inne proporcje niz zrzut')
            else: self.reasons.append('Niepelne metadane geometrii okna')
        self.valid=not self.reasons

    def rect(self, rect):
        if len(rect)!=4 or not finite(rect): raise ValueError('Nieprawidlowy prostokat')
        x,y,w,h=rect;sx,sy=self.scale
        result=[x*sx,y*sy,w*sx,h*sy]
        if min(x,y)<0 or min(w,h)<=0 or (x+w)*sx>self.width+.01 or (y+h)*sy>self.height+.01:
            raise ValueError('Prostokat poza obrazem')
        return result

    def point(self, point):
        x,y=point
        if not finite(point) or not 0<=x<self.width or not 0<=y<self.height:
            raise ValueError('Cel poza obrazem')
        return dict(client_pixels=[round(x,2),round(y,2)],
                    screen_logical=[round(self.origin[0]+x/self.logical_scale[0],2),
                                    round(self.origin[1]+y/self.logical_scale[1],2)] if self.origin else None)

    def summary(self):
        return dict(frame_size=[self.width,self.height],profile_scale=self.scale,
                    screen_logical_origin=self.origin,pixels_per_logical_unit=self.logical_scale,
                    status='valid_transform' if self.valid else 'blocked',reasons=self.reasons,
                    position_known=self.origin is not None,
                    note='Poprawna transformacja nie potwierdza slotow ani legalnosci')


def center(rect):
    x,y,w,h=rect
    return [x+w/2,y+h/2]


def inside(point,rect):
    x,y,w,h=rect
    return x<=point[0]<x+w and y<=point[1]<y+h


def slot_geometry(state, profile, calibration):
    rows=[]
    for area,canonical in CANONICAL.items():
        for card in state.get('zones',{}).get(area,{}).get('cards',[]):
            row=dict(area=area,visual_order=card.get('visual_order',{}),slot=card.get('slot',{}),
                     name=card.get('name',{}),present=card.get('present',{}),status='uncertain')
            try:
                region=calibration.rect(profile['regions'][area])
                x,y,w,h=card['bbox'];cw,ch=canonical
                if not finite([x,y,w,h]) or min(x,y)<0 or min(w,h)<=0 or x+w>cw or y+h>ch:
                    raise ValueError('BBox poza kanonicznym obszarem strefy')
                rx,ry,rw,rh=region
                row['bbox_client']=[rx+x*rw/cw,ry+y*rh/ch,w*rw/cw,h*rh/ch]
                row['center']=calibration.point(center(row['bbox_client']))
                if calibration.valid and known(card.get('slot')) and known(card.get('present')) and card['present']['value'] is True:
                    slot=card['slot']['value'];capacity={'shop':8,'board':7,'hand':10}[area]
                    if type(slot) is not int or not 0<=slot<capacity: raise ValueError('Nieprawidlowy indeks slotu')
                    row['status']='confirmed'
                else: row['reason']='Niepotwierdzony slot, obecnosc lub kalibracja'
            except (ValueError,KeyError,TypeError) as error:
                row['status']='blocked';row['reason']=str(error)
            rows.append(row)
    # Duplicate slot identities never produce executable geometry.
    for row in rows:
        if row['status']=='confirmed' and sum(r['area']==row['area'] and r.get('slot',{}).get('value')==row['slot']['value'] for r in rows)>1:
            row['status']='blocked';row['reason']='Powtorzony indeks slotu'
    return rows


def preview(state, profile, calibration, slots, action, *, ui_contract=None):
    result=dict(action=action,status='blocked',reason='Brak zweryfikowanej akcji do wykonania',plan=None,target=None)
    if type(action) is not int or not 0<=action<245: return result
    if not calibration.valid:
        result['reason']='Niepoprawna kalibracja';return result
    from .play_validation import check_play
    play = check_play(state, action)
    if play and play['status'] == 'illegal':
        result['reason'] = '; '.join(play['reasons'])
        return result
    if action==0:
        result.update(status='mapped',plan=dict(kind='wait'),reason='Czekanie na koniec zakupow; bez klikniecia');return result
    area,slot=None,None
    if 8<=action<16: area,slot='shop',action-8
    elif 16<=action<23: area,slot='board',action-16
    elif 46<=action<126: area,slot='hand',(action-46)//8
    elif 30<=action<46:
        from .client_actions import current_contract
        contract=current_contract(state,action)
        if contract and contract['status']=='confirmed':
            target=contract['target'];rect=calibration.rect(target['bbox']);point=center(rect)
            result.update(status='mapped',target=dict(area=target['area'],physical_slot=target['physical_slot'],**calibration.point(point)),
                plan=dict(kind='click',point=dict(zip(('x','y'),point))),
                reason='Wybor dostepnej opcji UI; jej identyfikator i skutek nie sa zgadywane')
            return result
        result['reason']='Brak skalibrowanych pol wyboru';return result
    if area:
        matches=[r for r in slots if r['area']==area and r.get('slot',{}).get('value')==slot and r['status']=='confirmed']
        if len(matches)!=1:
            result.update(reason=f'Brak jednoznacznego potwierdzonego slotu {area}[{slot}]',target=dict(area=area,slot=slot));return result
        source=matches[0]['center']['client_pixels']
        result['source']=calibration.point(source)
        if area=='shop':
            target_area='hand';target=center(calibration.rect(profile['regions']['hand']))
        else:
            from .client_actions import current_contract
            contract=ui_contract if ui_contract is not None else current_contract(state,action)
            if contract and contract['status']=='confirmed':
                if area=='board':
                    target_rect=calibration.rect(profile.get('client_targets',{}).get('sell',[890,100,145,170]))
                    target=center(target_rect);target_area='tavern'
                else:
                    position=(action-46)%8
                    board=sorted([r for r in slots if r['area']=='board' and r['status']=='confirmed'],key=lambda r:r['slot']['value'])
                    target_rect=calibration.rect(profile['regions']['board']);target_area='board'
                    if not board:target=center(target_rect)
                    elif position==0:target=[board[0]['bbox_client'][0]-8,board[0]['center']['client_pixels'][1]]
                    elif position==len(board):
                        last=board[-1]['bbox_client'];target=[last[0]+last[2]+8,center(last)[1]]
                    elif position<len(board):target=[(board[position-1]['center']['client_pixels'][0]+board[position]['center']['client_pixels'][0])/2,center(target_rect)[1]]
                    else:
                        result['reason']='Pozycja poza potwierdzona plansza';return result
                if not inside(target,target_rect):
                    result['reason']='Cel poza wlasciwa strefa';return result
                result.update(status='mapped',target=dict(area=target_area,**calibration.point(target)),
                    plan=dict(kind='drag',**{'from':dict(zip(('x','y'),source)),'to':dict(zip(('x','y'),target))}),
                    reason='Mapowanie osobnego potwierdzonego kontraktu klienta; bez wysylania wejscia')
                return result
            result.update(target=dict(area='tavern' if area=='board' else 'board'),
                          reason='Brak potwierdzonego celu sprzedazy lub pozycji zagrania');return result
        target_rect=calibration.rect(profile['regions'][target_area])
        if not inside(source,calibration.rect(profile['regions'][area])) or not inside(target,target_rect):
            result['reason']='Cel poza oczekiwana strefa';return result
        result.update(target=dict(area=target_area,**calibration.point(target)),
                      plan=dict(kind='drag',**{'from':dict(zip(('x','y'),source)),'to':dict(zip(('x','y'),target))}),
                      status='mapped',reason='Geometria kupna; legalnosc sprawdzana oddzielnie')
        return result
    control={1:'refresh',2:'freeze',3:'upgrade'}.get(action)
    if control and control in profile.get('controls',{}):
        rect=calibration.rect(profile['controls'][control]);target=center(rect)
        result.update(status='mapped',target=dict(area='control:'+control,**calibration.point(target)),
                      plan=dict(kind='click',point=dict(zip(('x','y'),target))),reason='Srodek regionu przycisku; legalnosc sprawdzana oddzielnie')
    else: result['reason']='Akcja bez potwierdzonego mapowania celu'
    return result


def prepare_diagnostic(report, frame, profile, frame_id, digest, clock, metadata=None):
    state=report['reconstruction'];calibration=Calibration(frame.shape,profile,metadata)
    slots=slot_geometry(state,profile,calibration)
    decision=report['recommendation']
    try:
        target=preview(state,profile,calibration,slots,decision.get('action'))
    except (ValueError,KeyError,TypeError) as error:
        target=dict(action=decision.get('action'),status='blocked',reason=str(error),plan=None,target=None)
    reasons=[]
    if report.get('live_frame') and report.get('frame_age_seconds',float('inf'))>MAX_AGE_SECONDS:
        reasons.append('Obraz starszy niz 7 sekund po analizie; wymagany nowy aktualny odczyt')
    if decision.get('status')!='ready': reasons.append(decision.get('reason','Niepotwierdzona legalnosc'))
    action=decision.get('action')
    if type(action) is int and action!=0 and calibration.origin is None:
        reasons.append('Nieznane polozenie i skala okna wzgledem ekranu')
    if type(action) is int and 0<=action<245 and visible_actions(state)['values'][action]!=1:
        reasons.append('Niezalezna kontrola: legalnosc akcji nie jest potwierdzona')
    if target['status']!='mapped': reasons.append(target['reason'])
    # Even for a ready action, run the exact gate used by the executor.
    checked=False
    if not reasons:
        proof={str(decision['action']):dict(status='confirmed',frame_id=frame_id,pixel_sha256=digest,plan=target['plan'])}
        try:
            ActionTransaction(decision,frame_id,digest,state,proof,clock)
            checked=True
        except ValueError as error: reasons.append(str(error))
    move=report.get('move_report',{})
    raw=move.get('raw_proposal') or {}
    subset=move.get('verified_ui_subset_proposal') or {}
    proposal_target=safe_preview(state,profile,calibration,slots,raw.get('action'))
    subset_target=safe_preview(state,profile,calibration,slots,subset.get('action'))
    selection=move.get('selection',{}).get('selected') or {}
    selection_target=safe_preview(state,profile,calibration,slots,selection.get('action'))
    if move:move['selected_target']=selection_target
    if move:
        move['raw_target']=proposal_target
        move['verified_ui_subset_target']=subset_target
        move['execution_blockers']=list(dict.fromkeys(reasons))
        if proposal_target['status']!='mapped':
            move['raw_proposal_blockers']=[proposal_target['reason']]
        if (move.get('raw_legality') or {}).get('status')!='confirmed':
            move.setdefault('raw_proposal_blockers',[]).append((move.get('raw_legality') or {}).get('reason','Nieznana legalnosc'))
        move.setdefault('raw_proposal_blockers',[]).extend((move.get('raw_legality') or {}).get('missing',[]))
    return dict(mode='diagnostic',input_sent=False,calibration=calibration.summary(),slots=slots,
                zone_slot_states={a:state.get('zones',{}).get(a,{}).get('slot_states',[]) for a in CANONICAL},
                proposed_action=decision,anticipated_target=target,
                unverified_proposal_target=proposal_target,verified_ui_subset_target=subset_target,
                selected_advisory_target=selection_target,
                legal_ui_targets=[safe_preview(state,profile,calibration,slots,i) for i in visible_actions(state)['confirmed_legal']],
                executor_gate_passed=checked,status='would_execute' if checked else 'blocked',reasons=reasons)


def safe_preview(state,profile,calibration,slots,action):
    try: return preview(state,profile,calibration,slots,action)
    except (ValueError,KeyError,TypeError) as error:
        return dict(action=action,status='blocked',reason=str(error),plan=None,target=None)


def overlay(frame, diagnostic):
    image=frame.copy()
    for row in diagnostic['slots']:
        if 'bbox_client' not in row: continue
        x,y,w,h=map(round,row['bbox_client']);color=(0,190,0) if row['status']=='confirmed' else (0,180,255)
        cv2.rectangle(image,(x,y),(x+w,y+h),color,2)
        label=f"{row['area']} order={row['visual_order'].get('value','?')} slot={row['slot'].get('value','?')}"
        cv2.putText(image,label,(x,max(20,y-5)),cv2.FONT_HERSHEY_SIMPLEX,.45,color,1)
    plan = diagnostic.get('overlay_plan') or {}
    points = plan.get('points', [])
    if points:
        color = (0, 210, 0) if plan['scope'] == 'passed_gate' else (0, 185, 255)
        if len(points) == 2:
            cv2.arrowedLine(image, tuple(points[0]), tuple(points[1]), color, 3, tipLength=.12)
        for point in points:
            cv2.drawMarker(image, tuple(point), color, cv2.MARKER_CROSS, 26, 2)
        cv2.putText(image, f"{plan['scope']} | action {plan['action']} | {plan['kind']}",
                    (20, 65), cv2.FONT_HERSHEY_SIMPLEX, .7, color, 2)
    cv2.putText(image,'LIVE: SEE EXECUTION LOG' if diagnostic.get('live_mode') else 'DIAGNOSTIC: NO INPUT SENT',(20,35),cv2.FONT_HERSHEY_SIMPLEX,.8,(0,0,255),2)
    return image


def overlay_plan(diagnostic, width, height):
    candidates = (
        ('passed_gate' if diagnostic['executor_gate_passed'] else 'blocked',
         diagnostic['anticipated_target']),
        ('advisory', diagnostic['selected_advisory_target']),
        ('ui_subset', diagnostic.get('verified_ui_subset_target', {})),
        ('unverified', diagnostic['unverified_proposal_target']),
    )
    for scope, target in candidates:
        if target.get('status') != 'mapped':
            continue
        plan = target.get('plan') or {}
        kind = plan.get('kind')
        keys = {'click': ('point',), 'drag': ('from', 'to')}.get(kind)
        if not keys:
            continue
        points = []
        for key in keys:
            point = plan.get(key) or {}
            xy = point.get('x'), point.get('y')
            if not finite(xy):
                break
            x, y = xy
            if not (0 <= x < width and 0 <= y < height and round(x) < width and round(y) < height):
                break
            points.append([round(x), round(y)])
        if len(points) == len(keys):
            return dict(scope=scope, action=target.get('action'), kind=kind, points=points)
    return None


def summarize_frames(events):
    phases, sources, commands, blockers, recognition, overlay_scopes = (Counter() for _ in range(6))
    proposal_blockers = Counter()
    ui_plan_counts = Counter()
    buy_plan_counts, buy_blockers = Counter(), Counter()
    rule_unknown, stability = Counter(), Counter()
    timings = {}
    frames = recognized = planned = overlays = capture_errors = recognition_errors = 0
    for event in events:
        if event['event'] == 'capture_unavailable':
            capture_errors += 1
        elif event['event'] == 'recognition_error':
            recognition_errors += 1
        if event['event'] != 'diagnostic_frame':
            continue
        report = event['report']
        state = report['current_observation']
        trace = report['mouse_trace']
        if 'ui_intent_plan' in report:
            ui_plan_counts[report['ui_intent_plan']['status']] += 1
        for buy in report.get('ui_buy_intent_plans', []):
            buy_plan_counts[buy['status']] += 1
            buy_blockers.update(set(buy['reasons']))
        frames += 1
        sources['live_window' if report['live_frame'] else 'saved_image'] += 1
        phase = state.get('phase', {})
        for key, row in report.get('rule_sources', {}).items():
            if not known(row['fact']):
                rule_unknown[key] += 1
        for stage, seconds in report.get('timings_seconds', {}).items():
            timings.setdefault(stage, []).append(seconds)
        if 'frame_age_seconds' in report:
            timings.setdefault('frame_age', []).append(report['frame_age_seconds'])
        stability['frames_with_preview'] += bool(report.get('card_previews'))
        stability['frames_with_floating_card'] += bool(report.get('floating_cards'))
        stability['stale_live_frames'] += bool(report.get('freshness', {}).get('stale'))
        phase_known = known(phase)
        phases[phase['value'] if phase_known else 'unconfirmed'] += 1
        recognized += int(phase_known)
        if not phase_known:
            recognition['phase_unconfirmed'] += 1
        for area in ('shop', 'board', 'hand'):
            zone = state.get('zones', {}).get(area, {})
            cards = zone.get('cards', [])
            complete = zone.get('complete', {})
            stability[f'{area}_complete_frames'] += known(complete) and complete['value'] is True
            missing = sum(not (known(card.get('identity')) or known(card.get('family'))) for card in cards)
            recognition[f'{area}_cards_without_confirmed_identity_or_family'] += missing
            recognition[f'{area}_cards_with_confirmed_identity_or_family'] += len(cards) - missing
            recognition[f'{area}_exact_identity'] += sum(known(card.get('identity')) for card in cards)
            recognition[f'{area}_confirmed_family_without_exact_identity'] += sum(
                known(card.get('family')) and not known(card.get('identity')) for card in cards)
            recognition[f'{area}_confirmed_live_cost'] += sum(
                known(card.get('cost')) and card['cost'].get('source') != 'cached_bg_catalog'
                for card in cards)
        if trace['status'] == 'planned':
            planned += 1
            commands[trace['command']['kind']] += 1
        else:
            blockers.update(set(trace['reasons']))
            details = report.get('move_report', {}).get('raw_proposal_blockers', [])
            proposal_blockers.update({detail for detail in details if detail})
        plan = report['execution_diagnostic'].get('overlay_plan')
        if plan:
            overlays += 1
            overlay_scopes[plan['scope']] += 1
    return dict(frames=frames, sources=dict(sources), confirmed_phase_frames=recognized,
                ui_intent_plan_counts=dict(ui_plan_counts),
                ui_buy_plan_counts=dict(buy_plan_counts), ui_buy_reasons=dict(buy_blockers),
                phases=dict(phases), planned_frames=planned, blocked_frames=frames-planned,
                commands=dict(commands), blockers=dict(blockers), proposal_blockers=dict(proposal_blockers),
                recognition=dict(recognition),
                frames_with_drawable_plan=overlays, overlay_scopes=dict(overlay_scopes),
                unknown_rules=dict(rule_unknown), stability=dict(stability),
                timing_ms={stage:dict(samples=len(values), median=round(median(values)*1000,2),
                                      max=round(max(values)*1000,2)) for stage,values in timings.items()},
                capture_errors=capture_errors,
                recognition_errors=recognition_errors, input_sent=False,
                recognition_metric='program_confirmed_status_not_ground_truth_accuracy')


def rule_sources(state):
    """Describe visible clues independently of the simulator's rule facts."""
    sources = {
        'needs_action': ('Game.needs_action: alive, ended_turn, phase and pending stack',
                         'Phase and enabled controls describe individual UI interactions.'),
        'pending': ('Player.pending: simulator choice/target stack',
                    'A visible selection or dragged card blocks ordinary moves. Absence is not proof of an empty stack.'),
        'action_cap_reached': ('actions_this_turn, uncapped and RulesConfig.turn_action_caps',
                               'Simulator counter and configuration have no validated HUD mapping.'),
        'skipping': ('Player.skipping: hero effect and turn state',
                     'Disabled controls alone do not identify a skipped turn.'),
    }
    return {key:dict(engine_source=engine, visual_evidence_scope=visual,
                     fact=state.get('rules', {}).get(key, {}))
            for key,(engine,visual) in sources.items()}

