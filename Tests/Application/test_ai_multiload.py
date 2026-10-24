import unittest
try:
    import numpy as np
    from App.AI.tools.multiload_study import training_arrays,metrics
    AVAILABLE=True
except ImportError:
    AVAILABLE=False

@unittest.skipUnless(AVAILABLE,'Optional research packages required')
class MultiloadTests(unittest.TestCase):
    def test_weights_balance_classes_and_records(self):
        rows=[dict(label=0,load=19,low=[[1],[2]]),dict(label=0,load=64,low=[[3]]),dict(label=1,load=128,low=[[4]]*5)]
        X,y,w=training_arrays(rows,'low')
        self.assertAlmostEqual(w[y==0].sum(),w[y==1].sum())
        self.assertAlmostEqual(w[:2].sum(),w[2])
        self.assertEqual(X.shape,(8,2))
        self.assertEqual(X[-1,-1],1)
    def test_confusion_counts(self):
        r=metrics([dict(label=1,prediction=1),dict(label=1,prediction=0),dict(label=0,prediction=0),dict(label=0,prediction=0)])
        self.assertEqual((r['TP'],r['FN'],r['TN'],r['FP']),(1,1,2,0))
        self.assertEqual(r['balanced_accuracy'],.75)
    def test_single_class_rejected(self):
        with self.assertRaises(ValueError):training_arrays([dict(label=1,load=19,low=[[1]])],'low')
