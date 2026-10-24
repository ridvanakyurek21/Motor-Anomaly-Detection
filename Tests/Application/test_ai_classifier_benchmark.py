import unittest,copy
try:
    import numpy as np
    from App.AI.tools.classifier_benchmark import fit_score
    AVAILABLE=True
except ImportError:AVAILABLE=False

@unittest.skipUnless(AVAILABLE,'Optional research packages required')
class BenchmarkSeparationTests(unittest.TestCase):
    def test_target_labels_and_unrelated_target_do_not_change_score(self):
        def row(i,label):return dict(record_id=str(i),label=label,load=64,low=[[float(i+j)/10 for j in range(18)] for _ in range(3)])
        train=[row(i,int(i>3)) for i in range(8)]
        target=[row(2,0)];changed=copy.deepcopy(target);changed[0]['label']=1
        context={str(i):{k:dict(median=1,p05=0,p95=2) for k in ('rpm','current_a','bus_voltage_v')} for i in list(range(8))+[1000]}
        first,_=fit_score(train,target,context,'vibration','Logistic')
        second,_=fit_score(train,changed+[row(1000,1)],context,'vibration','Logistic')
        np.testing.assert_allclose(first,second[:1],atol=1e-12)
