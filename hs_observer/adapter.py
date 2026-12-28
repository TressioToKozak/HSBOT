"""Partial named TavernGym observation. Unknown never becomes empty or zero."""
from dataclasses import dataclass, field
from collections import Counter
import numpy as np
from .knowledge import known, reconstruct
from .schema import (FEATURE_NAMES, CARD_NAMES, FEATURE_INDEX, CARD_INDEX, MINION, ITEM,
                     CLIENT_VERSION, card_table, runtime_contract)


@dataclass
class PartialObservation:
    features: np.ndarray
    cards: np.ndarray
    legal_mask: np.ndarray | None = None
    source: str = 'unverified'
    blockers: list = field(default_factory=list)
    provenance: dict = field(default_factory=dict)

    def problems(self):
        reasons = list(self.blockers)
        if not np.isfinite(self.features).all(): reasons.append('missing_features')
        if not (self.cards >= 0).all(): reasons.append('missing_card_indices')
        if self.legal_mask is None: reasons.append('missing_verified_legal_mask')
        elif self.legal_mask.shape != (245,) or self.legal_mask.dtype != np.bool_: reasons.append('invalid_legal_mask')
        elif not self.legal_mask.any(): reasons.append('no_legal_actions')
        if self.source not in ('taverngym_verified', 'reconstructed_verified'): reasons.append('unverified_observation_origin')
        return list(dict.fromkeys(reasons))

    @property
    def complete(self):
        return not self.problems()

    def summary(self):
        missing_f = [FEATURE_NAMES[i] if i < len(FEATURE_NAMES) else str(i) for i in np.flatnonzero(~np.isfinite(self.features))]
        missing_c = [CARD_NAMES[i] if i < len(CARD_NAMES) else str(i) for i in np.flatnonzero(self.cards < 0)]
        groups = Counter(n.split('[')[0].split('.')[0] for n in missing_f)
        return dict(known_features=int(np.isfinite(self.features).sum()), total_features=len(self.features),
                    known_cards=int((self.cards >= 0).sum()), total_cards=len(self.cards),
                    legal_mask_known=self.legal_mask is not None, ready_for_ppo=self.complete,
                    blockers=self.problems(), missing_feature_names=missing_f, missing_card_names=missing_c,
                    missing_groups=dict(groups), source=self.source, provenance=self.provenance,
                    reason='; '.join(self.problems()) if not self.complete else None)


def from_simulator(game, seat=0):
    """Integration test route. Never use this state to complete a screenshot."""
    contract = runtime_contract()
    raw_f, raw_c = game.observe(seat)
    return PartialObservation(np.frombuffer(raw_f, dtype='<f4').copy(),
        np.frombuffer(raw_c, dtype='<i4').astype(np.int64),
        np.frombuffer(game.legal_mask(seat), dtype=np.uint8).astype(bool),
        source='taverngym_verified', blockers=list(contract['errors']),
        provenance=dict(contract, seat=seat, source='local_simulator_only'))


def adapt(state, num_features, num_cards):
    if (num_features, num_cards) != (3227, 124): raise ValueError('Nieobslugiwany schemat obserwacji')
    if state.get('schema_version') != 2: state = reconstruct(state)
    observation = PartialObservation(np.full(num_features, np.nan, np.float32),
                                     np.full(num_cards, -1, np.int64), source='reconstructed_screen')
    contract = runtime_contract()
    observation.provenance = contract
    observation.blockers.extend(contract['errors'])
    version = state.get('client_version', {})
    if not known(version): observation.blockers.append('screen_client_version_unknown')
    elif version['value'] != CLIENT_VERSION: observation.blockers.append('screen_simulator_version_mismatch')
    else: observation.source = 'reconstructed_verified'

    def put(name, value):
        if not isinstance(value, (int, float, np.number, bool)) or not np.isfinite(value):
            observation.blockers.append('invalid_numeric_fact:' + name)
        else: observation.features[FEATURE_INDEX[name]] = value

    for key, name, scale in [('health','health',40),('armor','armor',20),('gold','gold',10),('tavern','tier',6),
                             ('turn','turn',20),('upgrade_price','upgrade_price',10),('refresh_price','refresh_price',2)]:
        reading = state['fields'].get(key, {})
        if known(reading):
            value = reading['value'][0] if key == 'gold' and isinstance(reading['value'], list) else reading['value']
            if isinstance(value, (int, float)) and np.isfinite(value): put('global.' + name, value / scale)
            else: observation.blockers.append('invalid_field:' + key)
    phase = state['phase']
    if known(phase) and phase['value'] in ('hero_selection','shopping','combat','game_over'):
        put('global.hero_selection', float(phase['value'] == 'hero_selection'))
        put('global.game_over', float(phase['value'] == 'game_over'))
    table = card_table()
    import taverngym

    def exact_identity(reading, golden=None, require_variant=False):
        if not known(reading): return None
        row = table.get(reading['value'])
        if row is None:
            observation.blockers.append('card_not_in_simulator:' + str(reading['value'])); return None
        if require_variant:
            if not known(golden):
                observation.blockers.append('unresolved_golden_variant:' + row['id']); return None
            if not isinstance(golden['value'], bool) or bool(row.get('normal')) != golden['value']:
                observation.blockers.append('golden_variant_mismatch:' + row['id']); return None
        if taverngym.card_info(row['embedding_index'])[0] != row['id']:
            observation.blockers.append('runtime_card_index_mismatch:' + row['id']); return None
        return row

    hero = exact_identity(state.get('hero', {}).get('identity', {}))
    if hero:
        if hero['kind'] != 'hero': observation.blockers.append('hero_kind_mismatch')
        else: observation.cards[0] = hero['embedding_index']
    for i,power in enumerate(state.get('hero',{}).get('powers',[])[:2]):
        row=exact_identity(power.get('identity',{}))
        if row:
            if row['kind']!='hero_power': observation.blockers.append('hero_power_kind_mismatch')
            else: observation.cards[CARD_INDEX[f'power[{i}]']]=row['embedding_index']
    for area, capacity in [('board',7),('hand',10),('shop',8)]:
        zone = state.get('zones', {}).get(area, {})
        count = zone.get('count', {})
        full = known(zone.get('complete', {})) and zone['complete']['value'] is True
        count_value = count.get('value') if known(count) else None
        if count_value is not None and (type(count_value) != int or not 0 <= count_value <= capacity):
            observation.blockers.append('invalid_zone_count:' + area); count_value = None
        if area in ('board','hand') and count_value is not None: put('global.' + area + '_count', count_value / capacity)
        cards = zone.get('cards', [])
        slots = [c.get('slot', {}).get('value') for c in cards if known(c.get('slot', {}))]
        valid_slots = all(type(i) == int and 0 <= i < capacity for i in slots) and len(slots) == len(set(slots))
        if not valid_slots:
            observation.blockers.append('invalid_or_duplicate_slots:' + area); continue
        if full and (count_value is None or len(cards) != count_value or sorted(slots) != list(range(count_value))):
            observation.blockers.append('inconsistent_zone_coverage:' + area); full = False
        if full and any(not known(c.get('present', {})) or c['present']['value'] is not True for c in cards):
            observation.blockers.append('unconfirmed_zone_presence:' + area); full = False
        if full:
            # Established empty slots, never replacements for unknown information.
            fields = MINION if area == 'board' else ITEM
            for i in range(count_value, capacity):
                for name in fields: put(f'{area}[{i}].{name}', 0.)
                observation.cards[CARD_INDEX[f'{area}[{i}]']] = 0
        for card in cards:
            if not known(card.get('slot', {})): continue
            slot = card['slot']['value']
            if not known(card.get('present', {})) or card['present']['value'] is not True: continue
            base = f'{area}[{slot}].'
            put(base + 'present', 1.)
            kind = card.get('kind', {}).get('value') if known(card.get('kind', {})) else None
            is_minion = kind == 'minion' or area == 'board'
            row = exact_identity(card.get('identity', {}), card.get('golden'), is_minion)
            if row:
                if (row['kind'] == 'minion') != is_minion and kind is not None:
                    observation.blockers.append('card_kind_mismatch:' + row['id'])
                elif kind is not None or area == 'board': observation.cards[CARD_INDEX[f'{area}[{slot}]']] = row['embedding_index']
            prefix = base if area == 'board' else base + 'payload.'
            if area != 'board' and kind is not None:
                put(base + 'is_minion', float(is_minion)); put(prefix + 'present', 1.)
                for name in ('locked','temporary','combined','frozen_or_doomed','kept','marked'):
                    if known(card.get(name, {})): put(base + name, card[name]['value'])
                if known(card.get('cost', {})): put(base + 'cost', card['cost']['value'] / 5)
            if is_minion:
                for name, scale in [('attack',10),('health',10),('max_health',10),('tier',6),('golden',1),('attached_count',3),('shield_hits',3)]:
                    if known(card.get(name, {})): put(prefix + name, card[name]['value'] / scale)
                for keyword, reading in card.get('keywords', {}).items():
                    if known(reading) and prefix + 'keyword.' + keyword in FEATURE_INDEX:
                        put(prefix + 'keyword.' + keyword, reading['value'])
                for tribe, reading in card.get('tribes', {}).items():
                    if known(reading) and prefix + 'race.' + tribe in FEATURE_INDEX:
                        put(prefix + 'race.' + tribe, reading['value'])
    for opponent in state.get('opponents',[]):
        index=opponent.get('relative_index',{})
        if not known(index) or type(index['value'])!=int or not 0<=index['value']<7: continue
        if not known(opponent.get('memory_verified',{})) or opponent['memory_verified']['value'] is not True: continue
        i=index['value']
        # Encode a historical board through the same checked encoder. No other state
        # from the temporary projection is ever transferred to the real observation.
        historical=dict(schema_version=2,fields={},phase={},hero={},client_version=state.get('client_version',{}),
                        zones={'board':opponent['last_seen_board']})
        encoded=adapt(historical,3227,124)
        start=FEATURE_INDEX[f'opponent[{i}].board[0].present']
        observation.features[start:start+217]=encoded.features[68:285]
        card_start=CARD_INDEX[f'opponent[{i}].board[0]']
        observation.cards[card_start:card_start+7]=encoded.cards[19:26]
        observation.blockers.extend(encoded.blockers)
    return observation
