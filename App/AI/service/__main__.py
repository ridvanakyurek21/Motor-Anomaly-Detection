import argparse,json
from pathlib import Path
from .server import DEFAULT,load_model,profile_info
from .engine import evaluate
p=argparse.ArgumentParser();p.add_argument('command',choices=['status','evaluate']);p.add_argument('--request',type=Path);p.add_argument('--model',type=Path,default=DEFAULT);a=p.parse_args()
m=load_model(a.model)
if a.command=='status':r=profile_info(m)
else:
    if not a.request:p.error('--request required')
    r=evaluate(m,json.loads(a.request.read_text()))
print(json.dumps(r,indent=2,ensure_ascii=False,allow_nan=False))
