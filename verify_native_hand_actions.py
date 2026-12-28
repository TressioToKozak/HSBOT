"""Small local TavernGym fixtures; never touches the Hearthstone client."""
import json
import uuid
from pathlib import Path
import numpy as np
import taverngym


def fixture(card='BG36_520t',board_count=6,gold=10):
    game=taverngym.Game(seed=1701,config_json=json.dumps(dict(triple_copies=99)))
    for seat in range(8):
        mask=np.frombuffer(game.legal_mask(seat),np.uint8)
        choices=[i for i in range(30,46) if mask[i]]
        if choices:game.step(seat,choices[0])
    def command(cmd,**data):return json.loads(game.debug(json.dumps(dict(cmd=cmd,p=0,**data))))
    command('set_player',gold=gold,tier=4)
    for zone in ('hand','board','shop'):command('clear_zone',zone=zone)
    for _ in range(board_count):command('add_minion',zone='board',card='BGS_034')
    if card:command('add_spell' if card=='BG36_520t' else 'add_minion',zone='hand',card=card)
    command('add_minion',zone='shop',card='BGS_034')
    view=json.loads(game.view(0))
    if len(view['me']['board'])!=board_count or len(view['me']['hand'])!=int(card is not None):
        raise AssertionError('Fixture changed through game effects; refuse invalid test')
    return game


def run_cases():
    cases=[]
    specifications=[('lockbox_pos6','BG36_520t',6,52),('lockbox_pos0','BG36_520t',6,46),
        ('minion_pos6_room','BGS_034',6,52),('minion_full_board','BGS_034',7,52),
        ('freeze',None,1,2),('buy',None,1,8),('sell',None,1,16),('refresh',None,1,1)]
    for label,card,board_count,action in specifications:
        game=fixture(card,board_count);before=json.loads(game.view(0))
        mask=np.frombuffer(game.legal_mask(0),np.uint8).astype(bool)
        error=None
        try:game.step(0,action)
        except ValueError as exc:error=str(exc)
        after=json.loads(game.view(0))
        cases.append(dict(case=label,action=action,name=taverngym.action_name(action),mask_legal=bool(mask[action]),
            accepted=error is None,error=error,before=before,after=after,
            source='local_taverngym_fixture_not_screen',client_input_sent=False))
    return dict(native_version=taverngym.game_version(),build=taverngym.build_info(),build_matches_sources=taverngym.build_is_current(repo_root=Path(__file__).resolve().parent),cases=cases)


if __name__=='__main__':
    result=run_cases();path=Path('runs')/('native_hand_validation_'+uuid.uuid4().hex[:8]);path.mkdir()
    (path/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps([dict(case=c['case'],legal=c['mask_legal'],accepted=c['accepted'],error=c['error']) for c in result['cases']]))
    print(path)
