"""Real HTTP round trip and explicit synthetic perturbation checks; never real-fault accuracy."""
import copy,json,threading,urllib.request,urllib.error
from http.server import ThreadingHTTPServer
from .server import load_model,DEFAULT,handler
from .engine import evaluate
from .build import dump


def main():
    model=load_model(DEFAULT);out=DEFAULT.parent;r=json.loads((out/'example-request.json').read_text())
    baseline=evaluate(model,r);cases=[]
    for name,sensor,changes in [
        ('vibration_x4',1,{'x_raw':lambda x:x*4,'y_raw':lambda x:x*4,'z_raw':lambda x:x*4}),
        ('current_plus_0.15A',2,{'current_a':lambda x:x+.15}),
        ('rpm_half',5,{'rpm':lambda x:x*.5}),
        ('ntc_plus_10C',3,{'temperature_c':lambda x:x+10}),
        ('supply_drop_3V',2,{'voltage_v':lambda x:x-3}),
    ]:
        request=copy.deepcopy(r)
        for s in request['samples']:
            if s['sensor']==sensor:
                for k,fn in changes.items():s['values'][k]=fn(s['values'][k])
        result=evaluate(model,request)
        cases.append(dict(scenario=name,synthetic=True,baseline_score=baseline['anomaly_score'],score=result['anomaly_score'],review_required=result['review_required'],top_sensor=result['explanations'][0]['sensor']))
    assert all(c['review_required'] for c in cases), 'Synthetic deviation regression'
    assert [c['top_sensor'] for c in cases] == ['ADXL345','INA226','ENCODER','NTC','INA226'], 'Wrong sensor attribution'
    server=ThreadingHTTPServer(('127.0.0.1',0),handler(model));thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    address='http://127.0.0.1:'+str(server.server_port)
    try:
        health=json.load(urllib.request.urlopen(address+'/health',timeout=5));assert health['status']=='ok'
        req=urllib.request.Request(address+'/v1/evaluate',data=json.dumps(r).encode(),headers={'Content-Type':'application/json'})
        response=json.load(urllib.request.urlopen(req,timeout=5));assert response['anomaly_score']==baseline['anomaly_score']
        bad=copy.deepcopy(r);bad['samples']=[]
        req=urllib.request.Request(address+'/v1/evaluate',data=json.dumps(bad).encode(),headers={'Content-Type':'application/json'})
        try:urllib.request.urlopen(req,timeout=5);raise AssertionError('Invalid data accepted')
        except urllib.error.HTTPError as exc:
            assert exc.code==422;assert json.load(exc)['anomaly_score'] is None
        check=dict(http_health='passed',http_evaluation_matches_python=True,http_invalid_data_returns_422=True,synthetic_cases=cases,real_fault_accuracy_measured=False)
    finally:server.shutdown();server.server_close();thread.join(timeout=2)
    dump(out/'verification.json',check);print(json.dumps(check,indent=2))

if __name__=='__main__':main()
