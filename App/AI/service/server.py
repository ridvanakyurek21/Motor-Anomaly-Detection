"""Local HTTP integration service. Stateless; no UART, motor commands or cloud calls."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from .engine import SCHEMA,FLOORS,evaluate
from .decision import AlarmDecision

ROOT=Path(__file__).resolve().parents[3]
DEFAULT=ROOT/'App/AI/work/motor-1-v1/model.json'


def load_model(path):
    model=json.loads(Path(path).read_text())
    if model.get('schema')!=SCHEMA or not model.get('reference') or model['calibration_scale']<=0:
        raise ValueError('Unsupported/invalid model')
    import math
    if not math.isfinite(model['calibration_scale']):raise ValueError('Invalid calibration')
    expected=set(FLOORS)
    if model.get('relationship_features'):
        from .relationships import FLOORS as extra
        expected.update(extra)
    for row in model['reference']:
        if set(row['features'])!=expected or any(not math.isfinite(v) for v in row['features'].values()):raise ValueError('Invalid model features')
    return model


def profile_info(model):
    return dict(profile_id=model['profile_id'],schema=model['schema'],contract=model['contract'],
        software_status='local_integration_candidate',deployment_approved=False,reference_health_verified=False,
        score_is_probability=False,training_windows=len(model['reference']),
        limitations=['Only observed forward rotation setup','No verified real-fault evaluation','Calibration of NTC/encoder not verified','Unsupported conditions return no score'])


def handler(model):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup();self.connection.settimeout(5)
        def log_message(self,*args):pass
        def send_json(self,code,value):
            data=json.dumps(value,ensure_ascii=False,allow_nan=False).encode()
            self.send_response(code);self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
            self.end_headers();self.wfile.write(data)
        def do_GET(self):
            if self.path=='/health':return self.send_json(200,dict(status='ok',api_version='1',motor_control=False))
            if self.path=='/v1/profiles':return self.send_json(200,dict(profiles=[profile_info(model)]))
            if self.path=='/v1/profiles/'+model['profile_id']:return self.send_json(200,profile_info(model))
            self.send_json(404,dict(error='not_found'))
        def do_POST(self):
            if self.path not in ('/v1/evaluate','/v1/evaluate-sequence'):return self.send_json(404,dict(error='not_found'))
            try:
                if self.headers.get('Transfer-Encoding'):raise ValueError('Chunked requests unsupported')
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=2000000:raise ValueError('Body must be 1..2000000 bytes')
                if self.headers.get_content_type()!='application/json':raise ValueError('application/json required')
                raw=self.rfile.read(n)
                if len(raw)!=n:raise ValueError('Incomplete body')
                def reject_constant(value):raise ValueError('Nonfinite JSON value')
                request=json.loads(raw,parse_constant=reject_constant)
                if not isinstance(request,dict):raise ValueError('JSON object required')
                if request.get('profile_id',model['profile_id'])!=model['profile_id']:raise ValueError('Unknown profile')
                if self.path=='/v1/evaluate-sequence':
                    items=request.get('windows')
                    if not isinstance(items,list) or not 1<=len(items)<=128:raise ValueError('1..128 chronological windows required')
                    decision=AlarmDecision();results=[];previous_end=None
                    for item in items:
                        if not isinstance(item,dict):raise ValueError('Window must be an object')
                        start=item.get('start_us');end=item.get('end_us')
                        if type(start) is not int or type(end) is not int or (previous_end is not None and start<previous_end):raise ValueError('Windows must be chronological and non-overlapping')
                        previous_end=end
                        result=evaluate(model,item)
                        results.append(decision.apply(dict(start_us=start,end_us=end,**result)))
                    return self.send_json(200,dict(api_version='1',results=results,temporal_state_scope='this_batch'))
                result=evaluate(model,request)
                result['temporal_decision_applied']=False
                self.send_json(422 if result['status']=='invalid_data' else 200,dict(api_version='1',**result))
            except (ValueError,KeyError,TypeError,OverflowError,TimeoutError) as exc:
                self.send_json(400,dict(error='invalid_request',detail=str(exc)))
    return Handler


def main():
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8765);p.add_argument('--model',type=Path,default=DEFAULT);a=p.parse_args()
    model=load_model(a.model)
    server=ThreadingHTTPServer(('127.0.0.1',a.port),handler(model));server.daemon_threads=True
    print(f'Motor AI local API: http://127.0.0.1:{server.server_port} ; field approval pending',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
