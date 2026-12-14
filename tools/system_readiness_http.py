"""Isolated HTTP chaos audit. Own PTY, port, PIN, calibration and database; never a real board."""
import os,sys,tempfile,subprocess,time,urllib.request,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from App.AI.tools import fazd_v3_hybrid_eval as E
from App.AI import calibration_store
OUT=ROOT/'App/AI/work/system_readiness_20261214'

def main():
    with tempfile.TemporaryDirectory(prefix='motorscope-audit-') as td:
        tmp=Path(td);cal=tmp/'server-emulator/calibration.json'
        calibration_store.save(cal,dict(saved='audit-only healthy-10',state=E.commission('healthy-10')['state']))
        env=dict(os.environ,MOTORSCOPE_PIN='2468',MOTORSCOPE_TEST_URL='http://127.0.0.1:18880',MOTORSCOPE_TEST_CONTROL=str(cal.parent/'control.txt'),OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
        code="from pathlib import Path; import sys; from App.Server import device; device.DATA=Path(sys.argv[1])/'server'; from App.Server.__main__ import main; sys.argv=['audit','--host','127.0.0.1','--port','18880','--emulator','healthy-10'];main()"
        with (OUT/'http_server.log').open('w') as log:
            p=subprocess.Popen([sys.executable,'-c',code,str(tmp)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                deadline=time.monotonic()+60
                while True:
                    if p.poll() is not None:raise RuntimeError('isolated server exited')
                    try:
                        with urllib.request.urlopen(env['MOTORSCOPE_TEST_URL']+'/api/live',timeout=2) as r:
                            live=json.load(r)
                        if live['current']['motor']['state']=='ready':break
                    except OSError:pass
                    if time.monotonic()>deadline:raise TimeoutError('isolated server not ready')
                    time.sleep(.2)
                with (OUT/'http_chaos.log').open('w') as result:
                    cp=subprocess.run([sys.executable,'tools/app_chaos.py','3','20261214'],cwd=ROOT,env=env,stdout=result,stderr=subprocess.STDOUT,timeout=360)
                if cp.returncode:raise RuntimeError('chaos failed; see http_chaos.log')
            finally:
                p.terminate()
                try:p.wait(timeout=15)
                except subprocess.TimeoutExpired:p.kill();p.wait()
if __name__=='__main__':main()
