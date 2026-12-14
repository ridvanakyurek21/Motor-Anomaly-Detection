"""Saved-reference live CLI -> recorded-source replay parity on an isolated twin."""
import os,sys,tempfile,subprocess,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tools.board_emulator import RemoteBoard
from App.AI.tools import fazd_v3_hybrid_eval as E
from App.AI import calibration_store
OUT=ROOT/'App/AI/work/system_readiness_20261214'

def main():
    with tempfile.TemporaryDirectory(prefix='motorscope-replay-') as td:
        td=Path(td);cal=td/'cal.json';db=td/'samples.sqlite'
        calibration_store.save(cal,dict(saved='test',state=E.commission('healthy-10')['state']))
        env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1');board=RemoteBoard('healthy-10',engine='twin')
        try:
            cmd=[sys.executable,'-m','App.AI.tools.fazd_v3_live','--port-uart',board.port,'--db',str(db),'--use-calibration',str(cal),'--minutes','.2','--hold-s','6','--cycle','40','--no-auto-reset']
            with (OUT/'saved_live.log').open('w') as log:subprocess.run(cmd,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=60,check=True)
            sessions=[]
            for f in (ROOT/'App/Data/live-v3').glob('*/session.json'):
                meta=json.loads(f.read_text())
                if meta.get('args',{}).get('db')==str(db):sessions.append(f.parent)
            assert len(sessions)==1,sessions
            source=sessions[0];meta=json.loads((source/'session.json').read_text());assert meta['commissioning']
            # Intentionally no --db: replay must resolve the database saved in metadata.
            with (OUT/'saved_replay.log').open('w') as log:subprocess.run([sys.executable,'-m','App.AI.tools.fazd_v3_live','--replay-live',str(source)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=60,check=True)
            replay=sorted((ROOT/'App/Data/live-v3').glob('replay-live-'+source.name+'-*'))[-1]
            read=lambda p:[json.loads(s) for s in (p/'decisions.jsonl').read_text().splitlines() if s.strip()]
            before,after=read(source),read(replay);index={d['t_us']:d for d in after}
            keys=['duty','status','labels','ai_labels','suspect','quality','hints']
            missing=[d['t_us'] for d in before if d['t_us'] not in index]
            differences=[dict(t_us=d['t_us'],key=k) for d in before if d['t_us'] in index for k in keys if d.get(k)!=index[d['t_us']].get(k)]
            result=dict(original_decisions=len(before),replay_decisions=len(after),missing=missing,differences=differences,past_reference_embedded=True,source_database_from_metadata=True)
            (OUT/'saved_replay_result.json').write_text(json.dumps(result,indent=2)+'\n')
            assert before and len(before)==len(after) and not missing and not differences,result
            assert board.state()['state'] in (0,3) and board.state()['duty']==0
        finally:board.close()
if __name__=='__main__':main()
