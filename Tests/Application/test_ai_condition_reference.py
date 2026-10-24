import unittest
try:
    import numpy as np
    from App.AI.tools.condition_reference_study import ReferenceModel,choose_threshold
    AVAILABLE=True
except ImportError:AVAILABLE=False

@unittest.skipUnless(AVAILABLE,'Optional research dependencies required')
class ConditionReferenceTests(unittest.TestCase):
    def rows(self):
        return [dict(label=y,load=load,low=[[offset+y*3,offset+y*5],[offset+y*3+.1,offset+y*5+.2]])
                for load,offset in [(19,0),(64,10),(128,20)] for y in [0,1]]
    def test_threshold_separates_validation_scores(self):
        t=choose_threshold([0,1,3,4],[0,0,1,1])
        self.assertGreater(t,1);self.assertLess(t,3)
    def test_threshold_rejects_invalid_input(self):
        for scores,labels in [([1,2],[1,1]),([float('nan'),2],[0,1])]:
            with self.assertRaises(ValueError):choose_threshold(scores,labels)
    def test_prediction_does_not_update_reference(self):
        m=ReferenceModel('MultiPrototype').fit(self.rows(),'low')
        before={k:v.copy() for k,v in m.centers.items()}
        a=m.scores([dict(label=0,load=19,low=[[100,100]])])
        b=m.scores([dict(label=1,load=19,low=[[100,100]])])
        np.testing.assert_array_equal(a,b)
        for k in before:np.testing.assert_array_equal(before[k],m.centers[k])
    def test_training_load_offsets_are_removed(self):
        rows=self.rows();m=ReferenceModel('MultiPrototype').fit(rows,'low')
        s=m.scores([r for r in rows if not r['label']])
        np.testing.assert_allclose(s,np.repeat(s[0],3),atol=1e-6)
