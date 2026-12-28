"""Incremental read-only log/screen diagnostics. No input transport or live authority."""
import copy
import math
from pathlib import Path
import uuid

from .power_options import PowerOptionsParser
from .knowledge import known
from .log_model_review import observation
from .log_effects import verify
from .replay_sync import constraints, compatible
from partial_agent.observation import encode, HISTORY
from .log_scope import mode_supported,packet_supported,shared_candidate,DUOS


class PowerLogTail:
    """Start from the beginning for context, but never call backlog fresh.

    New option headers must start after the initial EOF. EOF never closes a
    partial packet. Replacement/truncation resets all parser context.
    """
    def __init__(self, path, max_bytes=4*1024*1024, shared_duos=False):
        self.shared_duos=shared_duos
        self.path=Path(path);self.max_bytes=max_bytes;self.parser=None
        self.offset=0;self.pending=b'';self.packet=None;self.received=None
        self.identity=None;self.prefix=b'';self.initial_size=0;self.error=None

    def reset(self, stat, prefix):
        self.parser=PowerOptionsParser('live-generation:'+uuid.uuid4().hex,shared_duos=self.shared_duos)
        self.offset=0;self.pending=b'';self.packet=None;self.received=None
        self.identity=(stat.st_dev,stat.st_ino);self.prefix=prefix
        self.initial_size=stat.st_size

    def poll(self, clock):
        self.error=None;completed=[]
        try:
            stat=self.path.stat()
            with self.path.open('rb') as stream:
                prefix=stream.read(len(self.prefix) if self.parser else min(256,stat.st_size))
                if self.parser is None or self.identity!=(stat.st_dev,stat.st_ino) or stat.st_size<self.offset or prefix!=self.prefix:
                    self.reset(stat,prefix)
                stream.seek(self.offset)
                data=stream.read(self.max_bytes)
            if not self.prefix and self.offset==0 and data:self.prefix=data[:256]
            base=self.offset-len(self.pending)
            self.offset+=len(data);buffer=self.pending+data
            lines=buffer.split(b'\n');self.pending=lines.pop()
            for line in lines:
                self.parser.feed(line.decode('utf-8',errors='replace').rstrip('\r'),base)
                base+=len(line)+1
            for packet in self.parser.snapshots:
                # A header already present at process startup is always backlog.
                fresh=packet['byte_offset']>=self.initial_size
                completed.append(copy.deepcopy(packet))
                self.packet=packet;self.received=clock if fresh else None
            self.parser.snapshots=[]
            caught_up=self.offset>=self.path.stat().st_size
            return dict(status='caught_up' if caught_up else 'catching_up',packets=completed,
                        generation=self.parser.source_id,offset=self.offset,mode=self.parser.mode,
                        filtered_packets=self.parser.filtered_packets,incomplete_packets=self.parser.incomplete_packets)
        except (OSError,ValueError) as error:
            self.error=type(error).__name__
            # On recovery even a same-sized replacement must start as backlog.
            self.parser=None;self.packet=None;self.received=None
            return dict(status='unavailable',reason=self.error,packets=[],generation=None)

    def current(self, clock, capture_started, max_age=15):
        packet=self.packet
        reason=None
        try:unread=self.path.stat().st_size>self.offset
        except OSError:unread=True
        if self.error or self.parser is None:reason='log_unavailable'
        elif unread:reason='log_backlog_not_consumed_or_missing'
        elif self.pending:reason='partial_log_line_at_eof'
        elif self.parser.mode is not None and not mode_supported(self.parser.mode,self.shared_duos):reason='unsupported_game_mode_'+self.parser.mode
        elif packet is None or self.received is None:reason='no_post_start_complete_option_packet'
        elif packet.get('validity_closed') or self.parser.packet is not None:reason='packet_invalidated_or_replacement_incomplete'
        elif not mode_supported(self.parser.mode,self.shared_duos) or self.parser.mode!=packet['mode'] or self.parser.game!=packet['game']:reason='mode_or_game_changed'
        elif not all(math.isfinite(v) for v in (clock,capture_started,self.received)) or not self.received<=capture_started<=clock:reason='packet_arrived_after_capture_or_bad_clock'
        elif clock-self.received>max_age:reason='packet_receive_age_exceeded'
        return dict(status='blocked' if reason else 'fresh_candidate',reason=reason,
                    packet=copy.deepcopy(packet) if reason is None else None,
                    receive_age=clock-self.received if self.received is not None else None,
                    freshness_scope='local_receive_time_not_server_timestamp',input_sent=False)


class LogScreenBridge:
    def __init__(self, timeout=15, max_frame_age=15, profile=None, shared_duos=False):
        self.shared_duos=shared_duos
        self.timeout=timeout;self.max_frame_age=max_frame_age
        self.profile=copy.deepcopy(profile)
        self.history=[];self.game=None;self.pending=None;self.last_packet=None
        self.last_clock=None;self.hold=None;self.effects=[];self.selected_digest=None

    def ingest(self, packets):
        for packet in packets:
            if not packet_supported(packet) or not mode_supported(packet.get('mode'),self.shared_duos):
                self.hold='unsupported_packet_scope';continue
            game=(packet['source_id'],packet['game'],packet['local_controller'],packet.get('mode'))
            if self.game!=game:
                self.game=game;self.history=[];self.pending=None;self.last_packet=None;self.hold=None;self.selected_digest=None;self.effects=[]
            if self.pending:
                effect=verify(self.pending['packet'],packet,self.pending['candidate'])
                if effect['status']=='compatible_observed_effect':
                    self.effects.append(effect);self.effects=self.effects[-8:];self.pending=None
                elif packet['byte_offset']>self.pending['packet']['byte_offset']:
                    # A different action may have happened. Never silently reissue.
                    self.hold='new_options_without_matching_effect'

    def update(self, state, view, agent, clock, capture_started, image_size, conflicts=False, frame_digest=None, metadata=None):
        result=dict(status='blocked',reason=view.get('reason'),selected=None,ranking=[],
                    input_sent=False,executable=False,full_mask_known=False,
                    effects=copy.deepcopy(self.effects),pending_action=self.pending['candidate']['action'] if self.pending else None)
        if not math.isfinite(clock) or not math.isfinite(capture_started) or clock<capture_started or (self.last_clock is not None and clock<self.last_clock):
            return dict(result,reason='invalid_or_backwards_clock')
        self.last_clock=clock
        if known(state.get('phase')) and state['phase']['value']=='combat':
            abandoned=self.pending['candidate']['action'] if self.pending else None
            self.pending=None;self.hold=None
            return dict(result,status='observe_combat',reason='confirmed_combat_no_input_no_effect_attribution',
                        pending_action=None,abandoned_diagnostic_proposal=abandoned)
        if view['status']!='fresh_candidate':return result
        if clock-capture_started>self.max_frame_age:return dict(result,reason='screen_analysis_too_old')
        if conflicts:return dict(result,reason='tracker_conflicts')
        if not known(state.get('phase')) or state['phase']['value']!='shopping':return dict(result,reason='screen_not_confirmed_shopping')
        unobstructed=state.get('client_ui',{}).get('unobstructed',{})
        if state.get('transient_card_candidates') or (known(unobstructed) and unobstructed['value'] is False):
            return dict(result,reason='screen_obstructed_or_transient_interaction')
        packet=view['packet']
        if not packet_supported(packet) or not mode_supported(packet.get('mode'),self.shared_duos):
            return dict(result,reason='unsupported_packet_scope')
        result.update(mode=packet['mode'],action_scope=packet.get('action_scope'),full_duos_supported=False)
        game=(packet['source_id'],packet['game'],packet['local_controller'],packet.get('mode'))
        if self.game!=game:return dict(result,reason='unprocessed_game_or_perspective_change')
        facts=constraints(dict(current_observation=state));log_state=observation(packet)
        matches,anchors=compatible(facts,log_state)
        if not matches:return dict(result,reason='screen_log_card_or_count_contradiction')
        if anchors<2:return dict(result,reason='need_two_current_positioned_card_id_anchors')
        if self.hold:return dict(result,reason=self.hold)
        if self.pending:
            return dict(result,reason='effect_timeout_no_retry' if clock-self.pending['clock']>self.timeout else 'awaiting_matching_event_and_transition')
        if frame_digest is not None and frame_digest==self.selected_digest:
            return dict(result,reason='unchanged_pixels_since_previous_proposal')
        key=(packet['source_id'],packet['game'],packet['packet_id'],packet['byte_offset'])
        if key==self.last_packet:return dict(result,reason='same_option_packet_no_repeat')
        # Keep the current screen's fields/phase; no old 3227-feature completion.
        combined=copy.deepcopy(state)
        for area,zone in log_state['zones'].items():
            combined['zones'][area]=copy.deepcopy(zone)
        self.history=(self.history+[encode(combined)])[-HISTORY:]
        scores=agent.logits(self.history);order=scores.argsort(descending=True,stable=True).tolist()
        if len(order)!=245 or not all(math.isfinite(float(x)) for x in scores):return dict(result,reason='invalid_model_ranking')
        candidates={c['action']:c for c in packet['candidates'] if packet['mode']!=DUOS or shared_candidate(c)}
        from .diagnostic_execution import Calibration,slot_geometry,preview
        calibration=None;geometry_rows=[]
        if self.profile:
            calibration=Calibration((image_size[1],image_size[0],3),self.profile,metadata)
            geometry_rows=slot_geometry(state,self.profile,calibration)
        selected=None;rows=[]
        for rank,action in enumerate(order,1):
            candidate=candidates.get(action);reason='no_supported_client_option';target=None
            if candidate:
                area={'buy':'shop','sell':'board','play':'hand'}.get(candidate['kind'])
                if area is None:reason='ui_control_not_screen_bound'  # Never freeze as fallback.
                else:
                    slot=candidate['slot']
                    cards=[c for c in state['zones'].get(area,{}).get('cards',[]) if known(c.get('slot')) and c['slot']['value']==slot]
                    if len(cards)!=1:reason='source_slot_not_confirmed'
                    else:
                        card=cards[0];identity=card.get('identity',{})
                        # The screen may establish family/position while the current
                        # client option supplies exact ID. Never relabel the visual
                        # variant as confirmed or guess a golden ID from its family.
                        family=card.get('family',{})
                        exact=known(identity) and not identity.get('retained_from_memory') and identity['value']==candidate['card_id']
                        bound_family=(not known(identity) and known(family) and not family.get('retained_from_memory') and
                                      family['value']==candidate['card_id'])
                        source_rows=[r for r in geometry_rows if r['area']==area and r.get('slot',{}).get('value')==slot and r['status']=='confirmed']
                        mapped=preview(state,self.profile,calibration,geometry_rows,action) if calibration and len(source_rows)==1 else None
                        if not known(card.get('present')) or card['present']['value'] is not True:reason='source_presence_not_confirmed'
                        elif not (exact or bound_family):reason='source_card_id_or_family_not_bound_to_log'
                        elif len(source_rows)!=1:reason='source_geometry_invalid_or_uncalibrated'
                        elif not mapped or mapped['status']!='mapped':reason='destination_or_target_not_screen_bound'
                        else:
                            reason='diagnostic_candidate_screen_and_log_agree'
                            target=dict(area=area,slot=slot,entity_id=candidate.get('target_entity',candidate.get('actor_entity')),
                                bbox_canonical=card['bbox'],bbox_client=source_rows[0]['bbox_client'],geometry=mapped,
                                card_id=candidate['card_id'],
                                identity_source='screen_exact_and_client_option' if exact else 'client_option_exact_id_screen_family_only',
                                visual_variant_confirmed=exact)
            accepted=reason=='diagnostic_candidate_screen_and_log_agree'
            row=dict(rank=rank,action=action,logit=float(scores[action]),reason=reason,accepted=accepted,target=target)
            rows.append(row)
            if accepted and selected is None:selected=dict(row,candidate=candidate)
        if selected:
            self.last_packet=key
            self.selected_digest=frame_digest
            self.pending=dict(packet=copy.deepcopy(packet),candidate=copy.deepcopy(selected['candidate']),clock=clock)
        return dict(result,status='new_diagnostic_proposal' if selected else 'blocked',
                    reason='input_disabled_effect_not_attributed_to_bot' if selected else 'no_screen_bound_active_candidate',
                    selected=selected,ranking=rows,anchors=anchors,history_length=len(self.history),
                    pending_action=selected['action'] if selected else None)
