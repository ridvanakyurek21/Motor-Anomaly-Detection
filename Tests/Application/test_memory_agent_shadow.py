import copy
import unittest
from App.AI.tools.memory_agent_shadow import eligible,family,compare,agent_keep,validate,tool,check_args,placement


def case(sid='a',available=1,faults=()):
    from App.AI.tools.memory_agent_shadow import FLOORS
    return dict(source_id=sid,family=sid,available_ns=available,start_wall_ns=0,duty=60,setup='S',mount='fixed',adxl='motor',
                case_id=sid,operator_faults=list(faults),values={k:1. for k in FLOORS},quality_bad=False)


def target():
    c=case('test');c.update(start_wall_ns=10,candidate='overload',guard=None,onset=copy.deepcopy(c['values']),after=copy.deepcopy(c['values']))
    return c


class MemoryTests(unittest.TestCase):
    def test_placement_requires_explicit_evidence(self):
        s={'setup_group':'S1','setup':{}}
        self.assertEqual(placement(s),'unknown')
        s['reasons']=['S1: ADXL kart üzerinde; envanter kanıtı']
        self.assertEqual(placement(s),'on_board_not_motor')
        s['setup']['adxl']='taped_to_motor'
        self.assertEqual(placement(s),'taped_to_motor')

    def test_time_family_setup_exclusions(self):
        t=target();a=case()
        self.assertTrue(eligible(a,t))
        for key,value in [('source_id','test'),('family','test'),('available_ns',10),('duty',80),('mount','other'),('setup','other')]:
            b=dict(a);b[key]=value
            self.assertFalse(eligible(b,t),(key,value))
        self.assertEqual(family('tg-R5-r3'),family('tg-R5-b'))
        self.assertEqual(family('imbalance-04-pre'),family('imbalance-04'))

    def test_two_records_and_onset_peak_are_required(self):
        t=target();a=case();b=case('b')
        self.assertTrue(compare(t,[a])['numeric_keep'])
        self.assertFalse(compare(t,[a,b])['numeric_keep'])
        t['onset']['current_mean_ma']=30
        self.assertTrue(compare(t,[a,b])['numeric_keep'])

    def test_time_scales_match_and_duplicate_record_is_one_vote(self):
        t=target();a=case();b=case('b')
        for c in [a,b]:c['onset_values']={k:10. for k in c['values']}
        t['onset']={k:10. for k in t['onset']}
        self.assertFalse(compare(t,[a,b])['numeric_keep'])
        self.assertEqual(compare(t,[a,a])['healthy_records'],1)
        self.assertTrue(compare(t,[a,a])['numeric_keep'])

    def test_close_fault_is_not_normalized_away(self):
        t=target()
        self.assertTrue(compare(t,[case(),case('b'),case('f',faults=['overload'])])['near_fault'])
        self.assertTrue(compare(t,[case(),case('b'),case('f',faults=['overload'])])['numeric_keep'])

    def test_agent_requires_real_comparison_and_valid_receipt(self):
        t=target();t['comparison']=compare(t,[case(),case('b')])
        a=dict(karar='bastir',skor=0,evidence_ids=['comparison'],gerekce='sayısal karşılaştırma')
        self.assertFalse(agent_keep(a,t,['compare_history']))
        self.assertTrue(agent_keep(a,t,['search_history']))
        t['guard']='named_physics_rule'
        self.assertTrue(agent_keep(a,t,['compare_history']))
        with self.assertRaises(ValueError):validate(a,{'history'})
        self.assertEqual(validate(a,{'comparison'}),a)

    def test_tool_scope_accepts_bound_fields_only(self):
        t=target()
        check_args({},t);check_args({'candidate':'overload','duty':60},t)
        for args in [{'duty':80},{'candidate':'sensor'},{'path':'/tmp/data'}]:
            with self.assertRaises(ValueError):check_args(args,t)
        a=dict(karar='bastir',skor=0,evidence_ids=['a'],gerekce='önceki kayıt')
        self.assertEqual(validate(a,{'comparison','a'}),a)

    def test_unknown_tool_and_future_records_cannot_leak(self):
        t=target();future=case('future',available=20)
        with self.assertRaises(ValueError):tool('shell',t,[future])
        self.assertEqual(tool('search_history',t,[future])['matches'],[])

if __name__=='__main__':unittest.main()
