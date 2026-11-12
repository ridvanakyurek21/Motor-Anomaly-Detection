from App.PC.motor_reference import full_pwm_plan,ramp_steps,timing

def test_full_protocol_has_separate_blocks_and_all_high_levels():
    plan=full_pwm_plan()
    for role in ('reference','calibration','validation'):
        levels={p['pwm'] for p in plan if p['role']==role and not p.get('capability_probe')}
        assert set(range(40,101,5)) <= levels
        assert 0 in levels
    for level in [35,30,25,20,15,10,5,1]:
        assert {p['role'] for p in plan if p['pwm']==level}=={'reference','calibration','validation'}
    assert plan[0]['pwm']==plan[-1]['pwm']==0
    assert timing(plan,True,True)['scheduled_seconds']==7637

def test_low_stop_never_accelerates_to_forty():
    assert ramp_steps(5,0,1,minimum=1)==[]
    assert ramp_steps(40,35,1,minimum=1)==[39,38,37,36,35]
    assert ramp_steps(0,40,1,minimum=1)==[40]
    assert all(abs(b-a)<=1 for a,b in zip([40]+ramp_steps(40,100,1),ramp_steps(40,100,1)))

def test_candidate_training_does_not_replace_live_binding(tmp_path,monkeypatch):
    import copy,json
    from pathlib import Path
    from App.AI.service import train_collected
    source=Path(__file__).resolve().parents[2]/'App/AI/work/motor-1-v1'
    model=json.loads((source/'model.json').read_text())
    data=json.loads((source/'features.json').read_text())
    name='synthetic-protocol-test'
    session=tmp_path/'App/Data/motor-reference'/name;session.mkdir(parents=True)
    (session/'session.json').write_text(json.dumps({'profile':'full-pwm'}))
    rows=[]
    for group,role in [('training','reference'),('calibration','calibration'),('evaluation','validation')]:
        for row in data[group]:
            value=copy.deepcopy(row);value['role']=role;rows.append(value)
    monkeypatch.setattr(train_collected,'ROOT',tmp_path)
    monkeypatch.setattr(train_collected,'read_session',lambda _: (model['contract'],rows,[],[]))
    live=tmp_path/'Backend/.local/motor-1-edge/local-model.json';live.parent.mkdir(parents=True);live.write_text('unchanged')
    report=train_collected.train_session(name)
    assert report['training_windows']==336 and report['calibration_windows']==184
    assert report['active_model_changed'] is False and report['deployment_approved'] is False
    assert live.read_text()=='unchanged'

def test_quick_blocks_are_short_and_keep_slow_ramps():
    from App.PC.motor_reference import quick_pwm_plan
    for role in ('reference','calibration','validation'):
        phases=quick_pwm_plan(block=role)
        assert {p['pwm'] for p in phases}=={0,40,50,60,70,80,90,100}
        assert all(p['role']==role for p in phases)
        assert phases[0]['pwm']==phases[-1]['pwm']==0
        assert timing(phases,True,True)['scheduled_seconds']==747

def test_edge_history_prefix_restored_without_relabelling(tmp_path):
    import struct
    from App.PC.gateway import Store
    from App.PC.hardware_test import restore_history
    device='board'
    def raw(record):return struct.pack('<BBBBIIQIiiii',1,130,1,0,7,record,record*1000,record,0,1,2,3)
    edge=Store(tmp_path/'raw.sqlite',device,'cloud-installation','motor','profile')
    bench=Store(tmp_path/'bench.sqlite',device,'bench-installation','motor','profile')
    try:
        for i in range(1,5):edge.commit_sample(raw(i))
        bench.commit_sample(raw(5))
        assert bench.db.execute('select committed from streams where boot=7').fetchone()[0]==0
        restore_history(bench,[tmp_path/'raw.sqlite'],preserve_installations=True,boot=7)
        assert bench.db.execute('select committed from streams where boot=7').fetchone()[0]==5
        assert bench.db.execute('select installation from samples where record=1').fetchone()[0]=='cloud-installation'
        assert bench.db.execute('select installation from samples where record=5').fetchone()[0]=='bench-installation'
        assert bench.db.execute('select raw from samples where record=1').fetchone()[0]==raw(1)
        bench.commit_sample(raw(6))
        assert bench.db.execute('select committed from streams where boot=7').fetchone()[0]==6
    finally:edge.db.close();bench.db.close()

def test_explicit_history_ack_preserves_ownership_and_rejects_changed_bytes(tmp_path):
    import struct,pytest
    from App.PC.gateway import Store
    from App.PC.hardware_test import restore_history
    packet=struct.pack('<BBBBIIQIiiii',1,130,1,0,9,1,1000,1,0,1,2,3)
    bench=Store(tmp_path/'bench.sqlite','board','bench','motor','profile')
    edge=Store(tmp_path/'edge.sqlite','board','cloud','motor','profile')
    try:
        bench.commit_sample(packet)
        restore_history(edge,[tmp_path/'bench.sqlite'],preserve_installations=True)
        edge.commit_sample(packet) # exact retransmission ACK, no reassignment
        assert edge.db.execute('select installation from samples').fetchone()[0]=='bench'
        with pytest.raises(ValueError):edge.commit_sample(packet[:-1]+b'\x01')
    finally:bench.db.close();edge.db.close()
