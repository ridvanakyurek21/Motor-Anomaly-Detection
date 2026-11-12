"""Historical API observations; never auto-bind configuration to sample intervals."""
from App.PC.api_v1 import decode_result


def decode_observation(boot,kind,raw):
    if kind not in (129,133):raise ValueError('Result envelope required')
    if len(raw)<2 or raw[1]!=kind:raise ValueError('Stored kind disagrees with payload')
    d=decode_result(raw)
    if d['boot']!=boot:raise ValueError('Stored boot disagrees with payload')
    result=dict(boot=boot,request_id=d['id'],op=d['op'],result=d['result'],
                result_name=d['result_name'],device_ms=d['device_ms'],
                configuration_observed=False,automatic_interval_binding=False)
    if d['result']==0:
        for key in ('configuration','revision','sensor','capabilities','status','diagnostics'):
            if key in d:result[key]=d[key]
        result['configuration_observed']='configuration' in result
    return result
