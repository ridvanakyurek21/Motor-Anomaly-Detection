import unittest
try:
    import numpy as np
    from App.AI.tools.joint_target_study import representation,key
    AVAILABLE=True
except ImportError:AVAILABLE=False

@unittest.skipUnless(AVAILABLE,'Optional research dependencies required')
class JointTargetTests(unittest.TestCase):
    def test_pooled_representation_invariant_to_axis_permutation(self):
        a=np.arange(72,dtype=float).reshape(4,18)/10
        perm=np.concatenate([np.array([2,0,1])+start for start in range(0,18,3)])
        r=dict(low=a.tolist(),load=64);s=dict(low=a[:,perm].tolist(),load=64)
        np.testing.assert_allclose(representation(r,'low',True),representation(s,'low',True))
    def test_joint_objective_prefers_balanced_over_high_recall_only(self):
        good=dict(recall=.8,specificity=.8,balanced_accuracy=.8)
        bad=dict(recall=1.,specificity=.4,balanced_accuracy=.7)
        self.assertGreater(key(good),key(bad))
