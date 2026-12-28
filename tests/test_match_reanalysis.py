import copy
import json
import pytest
from reanalyze_live_match import transitions,run
from tests.test_client_actions import fixture,confirmed


def test_purchase_play_sale_are_candidates_never_execution_or_legality_proof():
    before=fixture()
    cases=[]
    after=copy.deepcopy(before);after['zones']['shop']['count']=confirmed(0);after['zones']['hand']['count']=confirmed(2);after['fields']['gold']=confirmed(7)
    cases.append((after,'purchase_candidate'))
    after=copy.deepcopy(before);after['zones']['hand']['count']=confirmed(0);after['zones']['board']['count']=confirmed(2)
    cases.append((after,'play_candidate'))
    after=copy.deepcopy(before);after['zones']['board']['count']=confirmed(0);after['fields']['gold']=confirmed(11)
    cases.append((after,'sale_candidate'))
    for after,kind in cases:
        result=transitions(before,after,4)
        assert any(r['kind']==kind and r['status']=='uncertain' for r in result)
        assert not transitions(before,after,30)
        after['phase']=confirmed('combat')
        assert not transitions(before,after,4)


def test_old_phase_cache_is_rejected(tmp_path):
    cache=tmp_path/'cache.json';cache.write_text(json.dumps(dict(scene_reader_sha256='old',frames=[])),encoding='utf-8')
    with pytest.raises(ValueError,match='different scene reader'):
        run([],tmp_path/'out',True,cache)
