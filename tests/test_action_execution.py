import unittest
from hs_observer.action_execution import ActionTransaction, effect, autonomous_loop
from hs_observer.knowledge import fact


def state(gold=3, hand=0, shop=3, board=0):
    return dict(fields={'gold':fact(gold,'confirmed')}, zones={
        name:{'count':fact(n,'confirmed')} for name,n in [('hand',hand),('shop',shop),('board',board)]})


class ExecutionTests(unittest.TestCase):
    def transaction(self, action=8):
        geometry={'8':dict(status='confirmed',frame_id='f',pixel_sha256='h',
                           plan=dict(kind='drag', **{'from':dict(x=20,y=20),'to':dict(x=40,y=40)}))}
        return ActionTransaction(dict(status='ready',action=action,
            legality_source='confirmed_visible_constraints'),'f','h',state(),geometry,0)

    def test_execute_verify_buy(self):
        transaction=self.transaction(); calls=[]
        transaction.issue(calls.append,'f','h',1)
        self.assertEqual(len(calls),1)
        self.assertEqual(transaction.verify(state(0,1,2),2),'confirmed')

    def test_generic_animation_is_not_success(self):
        transaction=self.transaction();transaction.issue(lambda _:None,'f','h',1)
        self.assertEqual(transaction.verify(state(),2),'pending_observation')
        self.assertEqual(transaction.verify(state(),16),'unverified_stop')

    def test_input_exception_cannot_be_retried(self):
        transaction=self.transaction()
        def fail(_): raise RuntimeError('unknown input outcome')
        with self.assertRaises(RuntimeError): transaction.issue(fail,'f','h',1)
        with self.assertRaises(ValueError): transaction.issue(lambda _:None,'f','h',2)

    def test_stale_or_other_frame(self):
        for frame,digest,clock in [('other','h',1),('f','other',1),('f','h',7.01)]:
            with self.assertRaises(ValueError): self.transaction().issue(lambda _:self.fail(),frame,digest,clock)

    def test_no_human_or_oracle_mask_in_autonomous_gate(self):
        for source in ['human_verified_subset','local_simulator_native_oracle_not_screen',None]:
            with self.assertRaises(ValueError):
                ActionTransaction(dict(status='ready',action=0,legality_source=source),'f','h',state(),{},0)

    def test_missing_geometry_blocks(self):
        with self.assertRaises(ValueError): self.transaction(9)

    def test_missing_observation_not_zero(self):
        self.assertFalse(effect(8,state(),dict(fields={},zones={})))

    def test_wait_verifies_phase_transition(self):
        transaction=self.transaction(0);transaction.issue(lambda _:None,'f','h',1)
        after=state();after['phase']=fact('combat','confirmed')
        self.assertEqual(transaction.verify(after,2),'confirmed')

    def test_autonomous_fixture_wait_combat_game_over_without_human(self):
        frames=[]
        for i,phase in enumerate(['shopping','combat','game_over']):
            s=state();s['phase']=fact(phase,'confirmed')
            frames.append(dict(state=s,frame_id=str(i),pixel_sha256=str(i),clock=i))
        iterator=iter(frames); calls=[]; logs=[]
        result=autonomous_loop(lambda:next(iterator),lambda _:dict(status='ready',action=0,
            legality_source='confirmed_visible_constraints'),calls.append,lambda *a:logs.append(a))
        self.assertEqual(result,'game_over'); self.assertEqual(calls,[{'kind':'wait'}])
        self.assertTrue(any(kind=='verification' for kind,_ in logs))

    def test_blocked_agent_never_calls_mouse(self):
        observation=dict(state=state(),frame_id='f',pixel_sha256='h',clock=0)
        result=autonomous_loop(lambda:observation,lambda _:dict(status='blocked',reason='missing screen proof'),
            lambda _:self.fail('Unexpected mouse input'),lambda *args:None)
        self.assertEqual(result,'blocked')


if __name__=='__main__':unittest.main()
