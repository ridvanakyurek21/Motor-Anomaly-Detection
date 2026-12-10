import unittest
from App.AI.fazd_v3 import hybrid as H
from App.AI.tools.v3_training_diagnosis import ai_trace, provenance


class TrainingDiagnosisTest(unittest.TestCase):
    def setup_model(self, feature='cur_med', value=.1):
        prior=dict(features={feature:0.0},tau={feature:4.0})
        model=H.NormalModel(prior).fit({40:[{feature:value}]*10})
        return prior,dict(model=model.state())

    def row(self,i,x,settled=True,phase=None):
        return dict(t_us=i*500000,duty=40,phase=phase or [40,0],settled=settled,x=x,named=[])

    def test_three_tick_persistence(self):
        prior,state=self.setup_model()
        out=ai_trace([self.row(i,{'cur_med':.2}) for i in range(3)],prior,state)
        self.assertEqual([r['alarm'] for r in out],[False,False,True])
        self.assertEqual(out[-1]['ai_labels'],['ai:overload'])

    def test_phase_change_resets_non_environment_persistence(self):
        prior,state=self.setup_model()
        rows=[self.row(i,{'cur_med':.2}) for i in range(3)]
        rows.append(self.row(3,{'cur_med':.2},phase=[40,1500000]))
        self.assertFalse(ai_trace(rows,prior,state)[-1]['alarm'])

    def test_environment_can_persist_while_unsettled(self):
        prior,state=self.setup_model('ntc',20.)
        rows=[self.row(i,{'ntc':30.},settled=False) for i in range(3)]
        self.assertEqual(ai_trace(rows,prior,state)[-1]['ai_labels'],['ai:thermal'])

    def test_missing_model_input_resets_persistence(self):
        prior,state=self.setup_model()
        rows=[self.row(i,{'cur_med':.2}) for i in range(2)]+[self.row(2,None)]+[self.row(3,{'cur_med':.2})]
        self.assertFalse(ai_trace(rows,prior,state)[-1]['alarm'])

    def test_parameter_intervention_does_not_change_named_alarm(self):
        prior,state=self.setup_model();rows=[self.row(i,{'cur_med':.2}) for i in range(3)]
        rows[-1]['named']=['sensor']
        broad=dict(prior,tau={'cur_med':1000.})
        self.assertTrue(ai_trace(rows,broad,state)[-1]['alarm'])
        self.assertEqual(ai_trace(rows,broad,state)[-1]['ai_labels'],[])

    def test_quantile_provenance_reproduces_actual_fit(self):
        run=dict(center={40:{'ntc':20.}},s_comm={40:{'ntc':.1}},ticks=[(40,{'ntc':20.+i/100}) for i in range(80)])
        fitted=H.fit_prior([run]);sources=provenance({'source-record':run},fitted)
        self.assertAlmostEqual(sources['ntc']['tau'],fitted['tau']['ntc'])
        self.assertTrue(all(r['run']=='source-record' for r in sources['ntc']['contributors']))
