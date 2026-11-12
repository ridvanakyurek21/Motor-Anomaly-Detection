"""One-command software acceptance. Uses temporary test databases; never UART."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--identity',action='store_true',help='Run isolated real Keycloak registration/PKCE acceptance')
    parser.add_argument('--stack',action='store_true',help='Run isolated launcher on 8080/8000/8082; close existing local stack first')
    args=parser.parse_args()
    out=ROOT/'docs/presentation/reports'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True)
    python=ROOT/'Backend/.venv/bin/python'
    flutter=os.environ.get('FLUTTER_BIN') or shutil.which('flutter') or '/tmp/motor-flutter-build/bin/flutter'
    frontend=ROOT/'Frontend/motor_console'
    env={**os.environ,'FLUTTER_SUPPRESS_ANALYTICS':'true','PUB_CACHE':os.environ.get('PUB_CACHE','/tmp/motor-pub-cache'),
         'XDG_CONFIG_HOME':os.environ.get('XDG_CONFIG_HOME','/tmp/motor-flutter-config'),
         'ANALYZER_STATE_LOCATION_OVERRIDE':'/tmp/motor-analyzer'}
    jobs=[('backend-and-ai',[str(python),'-m','pytest','Backend/tests',
        'Tests/Application/test_motor_ai_service.py','Tests/Application/test_motor_alarm_decision.py',
        'Tests/Application/test_motor_live_trial.py','Tests/Application/test_motor_reference.py',
        '-q','--junitxml='+str(out/'tests.xml')],ROOT),
        ('firmware-host-and-arm',[sys.executable,'App/PC/qualification.py','software'],ROOT),
        ('ai-http',[sys.executable,'-m','App.AI.service.verify'],ROOT),
        ('ai-replay',[sys.executable,'tools/presentation_ai.py'],ROOT),
        ('flutter-analyze',[flutter,'analyze'],frontend),
        ('flutter-tests',[flutter,'test','--reporter','expanded'],frontend),
        ('web-release',[flutter,'build','web','--release','--dart-define=API_URL=http://localhost:8000/',
            '--dart-define=OIDC_ISSUER=http://localhost:8080/realms/motor-local','--dart-define=ALLOW_DEMO=false'],frontend)]
    if args.identity:jobs.append(('identity',[str(python),'-m','Backend.tests.acceptance_identity'],ROOT))
    if args.stack:jobs.append(('stack',[str(python),'-m','Backend.tests.acceptance_stack'],ROOT))
    report={'started_utc':datetime.now(timezone.utc).isoformat(),'hardware_access':False,
            'production_approved':False,'checks':[]}
    for name,command,cwd in jobs:
        print('KONTROL:',name,flush=True)
        started=time.monotonic()
        with (out/(name+'.log')).open('w') as log:
            try:
                result=subprocess.run(command,cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=900)
                code=result.returncode
            except (OSError,subprocess.TimeoutExpired) as exc:
                log.write(str(exc));code=-1
        report['checks'].append({'name':name,'passed':code==0,'exit_code':code,'seconds':round(time.monotonic()-started,2),'log':name+'.log'})
        print(('PASS' if code==0 else 'FAIL')+': '+name,flush=True)
        (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    report['passed']=all(c['passed'] for c in report['checks'])
    report['model_sha256']=hashlib.sha256((ROOT/'App/AI/work/motor-1-v1/model.json').read_bytes()).hexdigest()
    (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    print('RAPOR:',out/'summary.json')
    raise SystemExit(0 if report['passed'] else 1)

if __name__=='__main__':main()
