"""Saved-calibration prechecks against a private twin; no real serial port or ST-Link."""
import os,sys,tempfile,subprocess,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tools.board_emulator import RemoteBoard
from App.AI.tools import fazd_v3_hybrid_eval as E
from App.AI import calibration_store
OUT=ROOT/'App/AI/work/system_readiness_20261214'

def main():
    with tempfile.TemporaryDirectory(prefix='motorscope-precheck-') as td:
        board=RemoteBoard('healthy-10',engine='twin');rows=[]
        try:
            cal=Path(td)/'cal.json';calibration_store.save(cal,dict(saved='test',state=E.commission('healthy-10')['state']))
            for healthy in [True,False]:
                board.i2c(healthy)
                start=len(board.commands)
                args=[sys.executable,'-m','App.AI.tools.fazd_v3_live','--port-uart',board.port,'--db',str(Path(td)/('good.sqlite' if healthy else 'bad.sqlite')),'--use-calibration',str(cal),'--precheck-only','--no-auto-reset']
                with (OUT/('precheck_good.log' if healthy else 'precheck_bad.log')).open('w') as log:
                    cp=subprocess.run(args,cwd=ROOT,env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1'),stdout=log,stderr=subprocess.STDOUT,timeout=40)
                assert cp.returncode==(0 if healthy else 1),cp.returncode
                assert not any(x[1] in (2,3) for x in board.commands[start:]),board.commands[start:]
                state=board.state()
                assert state['state'] in (0,3) and state['duty']==0,state
                rows.append(dict(healthy=healthy,returncode=cp.returncode,no_arm_or_duty=True,motor_stopped=True))
        finally:board.close()
        (OUT/'precheck_results.json').write_text(json.dumps(rows,indent=2)+'\n')
if __name__=='__main__':main()
