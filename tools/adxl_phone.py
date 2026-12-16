"""Read-only Android telemetry relay on a single private LAN address."""
import ipaddress
import sys
import urllib.request
import urllib.error

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
local = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@app.get('/api/{name}')
def read(name: str, request: Request, since: int = 0):
    if name not in ('info', 'live', 'alarms', 'adxl'):
        raise HTTPException(404)
    if request.url.hostname != request.scope['server'][0]:
        raise HTTPException(403)
    try:
        with local.open(f'http://127.0.0.1:8815/api/{name}?since={since}', timeout=2) as r:
            return Response(r.read(), media_type='application/json', headers={'Cache-Control':'no-store'})
    except OSError:
        raise HTTPException(503, 'Kart sunucusuna ulaşılamıyor') from None


if __name__ == '__main__':
    address = ipaddress.IPv4Address(sys.argv[1])
    if not any(address in ipaddress.ip_network(net) for net in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
        sys.exit('Özel ağ IPv4 adresi gerekli')
    uvicorn.run(app, host=str(address), port=8815, access_log=False)
