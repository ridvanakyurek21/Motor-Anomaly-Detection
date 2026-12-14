"""Exercise the real live CLI on a private firmware twin PTY; no hardware/reset access."""
import json,os,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tools.board_emulator import RemoteBoard
from App.AI import calibration_store
OUT=ROOT/'App/AI/work/system_readiness_20261214'

def main():
    with tempfile.TemporaryDirectory(prefix='motorscope-cli-audit-') as td:
        board=RemoteBoard('healthy-10',engine='twin')
        try:
            cal=Path(td)/'calibration.json'
            args=[sys.executable,'-m','App.AI.tools.fazd_v3_live','--port-uart',board.port,'--db',str(Path(td)/'samples.sqlite'),'--commission-s','30','--minutes','.2','--hold-s','5','--cycle','40,60,80','--no-auto-reset','--save-calibration',str(cal)]
            with (OUT/'live_cli.log').open('w') as log:
                cp=subprocess.run(args,cwd=ROOT,env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1'),stdout=log,stderr=subprocess.STDOUT,timeout=180)
            if cp.returncode:raise RuntimeError('live CLI exit '+str(cp.returncode))
            calibration_store.load(cal)
            state=board.state();text=(OUT/'live_cli.log').read_text()
            stopped=state['state'] in (0,3) and state['duty']==0
            assert 'İZLEME BAŞLADI' in text and stopped,state
            (OUT/'live_cli_result.json').write_text(json.dumps(dict(calibration_valid=True,monitoring_started=True,motor_stopped=stopped,returncode=cp.returncode),indent=2)+'\n')
        finally:board.close()
if __name__=='__main__':main()
