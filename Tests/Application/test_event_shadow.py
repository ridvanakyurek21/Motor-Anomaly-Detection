import copy
import unittest
from App.AI.tools.event_shadow import episodes,payload,simple_keep,llm_keep,validate


def tick(t,labels=(),duty=60):
    return dict(t_us=int(t*1e6),duty=duty,status='anomaly' if labels else 'normal',labels=list(labels),ai_labels=[],
        snapshot=dict(cur_ma=80,volt=12,ntc=25,bme=22,hum=40,vib=1),ai={'pct':0,'top':[]},quality=[],reasons={})


class EventShadowTests(unittest.TestCase):
    def test_merge_gap_and_duty(self):
        events=episodes([tick(0,['overload']),tick(4,['overload']),tick(10,['overload']),tick(11,['overload'],80)])
        self.assertEqual(len(events),3)
        self.assertEqual(events[0]['last_us'],4000000)

    def test_context_never_reads_after_deadline_or_final_endpoint(self):
        rows=[tick(x/2,['overload'] if 10<=x/2<=15 else ()) for x in range(80)]
        state={'base':{60:{}},'fast_base':{}}
        event={'candidate':'overload','duty':60,'onset_us':10000000,'last_us':999999999}
        original=copy.deepcopy(rows)
        p=payload(event,rows,[],state)
        changed=copy.deepcopy(rows)
        for d in changed:
            if d['t_us']>30000000:d['snapshot']['cur_ma']=99999
        self.assertEqual(p,payload(event,changed,[],state))
        self.assertNotIn('last_us',str(p))
        self.assertEqual(rows,original)
        self.assertFalse(simple_keep(p))

    def test_incomplete_context_retains_alarm(self):
        p={'context':{'same_duty_after_coverage':.7,'active_after_fraction':.1},'after':{'ai_pct':{'first':200}},'last_5s':{'ai_pct':{'median':70}}}
        self.assertTrue(simple_keep(p))
        p['context']['same_duty_after_coverage']=1
        self.assertFalse(simple_keep(p))
        p['last_5s']['ai_pct']['median']=190
        self.assertTrue(simple_keep(p))

    def test_llm_uncertainty_or_error_is_not_suppression(self):
        self.assertTrue(llm_keep(None))
        self.assertTrue(llm_keep({'karar':'belirsiz','anomali_skoru':0}))
        self.assertFalse(llm_keep({'karar':'gecici','anomali_skoru':39}))
        self.assertTrue(llm_keep({'karar':'gecici','anomali_skoru':40}))

    def test_schema_rejects_confidence_and_out_of_range_score(self):
        a=dict(anomali_skoru=50,karar='belirsiz',destekleyen_kanitlar=[],karsi_kanitlar=[],eksik_bilgiler=[])
        self.assertEqual(validate(a),a)
        a['anomali_skoru']=101
        with self.assertRaises(ValueError):validate(a)
        a['anomali_skoru']=True
        with self.assertRaises(ValueError):validate(a)


class ScoreTests(unittest.TestCase):
    def test_comparison_counts_lost_real_fault_and_healthy_separately(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import contextlib
        import io
        from App.AI.tools import event_shadow as S
        with tempfile.TemporaryDirectory() as tmp, patch.object(S,'OUT',Path(tmp)):
            sessions=[dict(session='negative',group='old',truth=[],healthy=True,duration_s=60,first_phase_us=0),
                      dict(session='positive',group='old',truth=['imbalance'],healthy=False,duration_s=60,first_phase_us=0),
                      dict(session='tagnegative',group='taguchi_conditional',truth=[],healthy=True,duration_s=60,first_phase_us=0)]
            events=[dict(event_id='n',session='negative',group='old',candidate='vibration',simple_keep=False,onset_us=1000000),
                    dict(event_id='p',session='positive',group='old',candidate='imbalance',simple_keep=True,onset_us=1000000)]
            S.dump(S.OUT/'sessions.json',sessions);S.dump(S.OUT/'events.json',events)
            calls=[dict(event_id='n',keep=True,wall_s=1,error=None,answer={'karar':'belirsiz'}),
                   dict(event_id='p',keep=False,wall_s=1,error=None,answer={'karar':'gecici'})]
            import json
            (S.OUT/'calls.jsonl').write_text('\n'.join(json.dumps(c) for c in calls)+'\n')
            with contextlib.redirect_stdout(io.StringIO()):S.score()
            m=S.read(S.OUT/'results.json')['metrics']
            self.assertEqual(m['old']['hybrid']['fault_target_hits'],1)
            self.assertEqual(m['old']['llm']['lost_vs_hybrid'],[['positive','imbalance']])
            self.assertEqual(m['old']['simple']['nominal_false_alarm_sessions'],0)
            self.assertEqual(m['taguchi_conditional']['llm']['healthy'],1)

if __name__=='__main__':unittest.main()
