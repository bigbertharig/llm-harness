import json
import os
import subprocess
import time
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).parents[1]/'tools'))
from harness_core.run_api import RunAPI, SCHEMA
from harness_core.recorder import RunRecorder


def test_idempotent_submit_input_cancel_and_restart(tmp_path):
    calls=[]
    api=RunAPI(tmp_path,lambda **kw:calls.append(kw),{})
    task={'schema':SCHEMA,'request_id':'task1','prompt':'work'}
    run=api.submit(task)['run_id']
    assert api.submit(task)['run_id']==run
    with pytest.raises(ValueError,match='reused'):
        api.submit(dict(task,prompt='different'))
    packet={'schema':SCHEMA,'request_id':'input1','mode':'steer','content':'new fact'}
    assert api.input(run,packet)['pending_inputs']==['input1']
    assert api.input(run,packet)['pending_inputs']==['input1']
    assert api.cancel(run)['state']=='cancelled'
    api.execute(run)
    assert not calls
    assert RunAPI(tmp_path,lambda **kw:None,{}).status(run)['state']=='cancelled'


def test_resume_never_replays_uncertain_dispatch(tmp_path):
    api=RunAPI(tmp_path,lambda **kw:None,{})
    run=api.submit({'schema':SCHEMA,'request_id':'a','prompt':'write'})['run_id']
    with api.connect() as db:
        db.execute("UPDATE runs SET state='running' WHERE id=?",(run,))
    resumed=RunAPI(tmp_path,lambda **kw:pytest.fail('replayed write'),{})
    assert resumed.status(run)['state']=='reconciliation_required'
    with pytest.raises(ValueError,match='reconciliation'): resumed.resume(run)


def test_execution_stable_ids_events_and_bounded_grants(tmp_path):
    def engine(**kwargs):
        recorder=RunRecorder(kwargs['journal_root'],kwargs['run_id'])
        recorder.emit('run.started')
        assert kwargs['input_source']('model_end')[0]['content']=='correction'
        recorder.emit('model.started', model_step_id='m')
        recorder.emit('model.completed', model_step_id='m', payload={'finish_reason':'stop'})
        recorder.emit('run.succeeded', payload={'reason':'completed'})
        return {'run':recorder.receipt(),'error':None,'answer':'done'}
    api=RunAPI(tmp_path,engine,{})
    with pytest.raises(ValueError,match='grant'):
        api.submit({'schema':SCHEMA,'request_id':'bad','prompt':'x','tool_profile':'workspace_git'})
    run=api.submit({'schema':SCHEMA,'request_id':'good','prompt':'x'})['run_id']
    api.input(run,{'schema':SCHEMA,'request_id':'steer','mode':'steer','content':'correction'})
    api.execute(run)
    assert api.status(run)['state']=='succeeded'
    assert api.status(run)['receipt']['run']['run_id']==run
    assert [e['sequence'] for e in api.events(run)['events']]==[0,1,2,3]
    assert api.events(run,0)['events'][0]['sequence']==1
    with pytest.raises(ValueError,match='cursor'): api.events(run,4)
    assert RunAPI(tmp_path,engine,{}).status(run)['state']=='succeeded'


@pytest.mark.parametrize('native', [False, True])
def test_run_api_recovers_pending_delayed_job_and_resumes_model(tmp_path, native):
    from project_agent import (WORKSPACE_JOB_TOOL_DEFINITION,
                               WORKSPACE_CODING_TOOL_DEFINITIONS, run_agent,
                               resume_delayed_job)
    from harness_core.journal import EventJournal
    fixture = Path(__file__).resolve().parents[1] / 'tools/fixtures/delayed_job.py'
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    (workspace / 'note.txt').write_text('AFTER_READ_MARKER_44')
    root = tmp_path / 'state'
    read_definition = next(row for row in WORKSPACE_CODING_TOOL_DEFINITIONS
                           if row['name'] == 'read_workspace_file')
    server = {'name': 'workspace_coding',
              'tools': ['run_workspace_job', 'read_workspace_file'],
              'definitions': [WORKSPACE_JOB_TOOL_DEFINITION, read_definition],
              'command': [sys.executable, str(Path(__file__).resolve().parents[1] /
                          'tools/workspace_coding_mcp.py'), '--root', '{workspace_root}']}
    config = {'gateway': 'http://provider', 'route': '/fake-model.gguf',
              'expected_model': 'fake:1b',
              'provider': {'schema': 'harness-direct-provider/1',
                           'route': '/fake-model.gguf', 'model': 'fake:1b',
                           'context_length': 8192, 'output_limit': 512},
              'allowed_profiles': ['none', 'workspace_coding'],
              'allowed_workspace_roots': [str(workspace)],
              'tool_servers': {'workspace_coding': server},
              'delayed_jobs': {'trial': {'argv': [sys.executable, str(fixture),
                  '--steps', '15', '--delay-ms', '100', '--marker', 'RESTART_MARKER_83'],
                  'timeout_s': 5}}}
    config_file = tmp_path / 'config.json'
    config_file.write_text(json.dumps(config))
    api = RunAPI(root, run_agent, config, recovery_engine=resume_delayed_job)
    task = {'schema': SCHEMA, 'request_id': 'restart-job-1',
            'prompt': 'Call run_workspace_job with name trial once, then report its marker.',
            'agent_type': 'coding', 'tool_profile': 'workspace_coding',
            'workspace_root': str(workspace), 'context_policy': 'conversation'}
    run_id = api.submit(task)['run_id']
    child = tmp_path / 'run_child.py'
    child.write_text('''import json,sys
from pathlib import Path
from harness_core.run_api import RunAPI
from project_agent import run_agent

def fake(_gateway,_route,messages,_cap,_timeout,_key,_tools):
    text=json.dumps(messages)
    if 'RESTART_MARKER_83' in text:
        message={'role':'assistant','content':'Recovered RESTART_MARKER_83.'}
        finish='stop'
    elif sys.argv[4] == '1':
        message={'role':'assistant','content':'',
                 'tool_calls':[{'id':'job_call_1','type':'function',
                     'function':{'name':'mcp__workspace_coding__run_workspace_job',
                                 'arguments':json.dumps({'name':'trial'})}}]}
        finish='tool_calls'
    else:
        message={'role':'assistant','content':json.dumps({
            'name':'mcp__workspace_coding__run_workspace_job',
            'arguments':{'name':'trial'}})}
        finish='stop'
    return {'choices':[{'message':message,'finish_reason':finish}],'usage':{}}
config=json.loads(Path(sys.argv[2]).read_text())
config['complete']=fake
RunAPI(Path(sys.argv[1]),run_agent,config).execute(sys.argv[3])
''')
    env = dict(os.environ)
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1] / 'tools')
    caller = subprocess.Popen([sys.executable, str(child), str(root),
                               str(config_file), run_id, str(int(native))], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 8
        journal = EventJournal(root / 'journals', run_id)
        while time.monotonic() < deadline:
            if journal.path.exists():
                events, state = journal.read()
                if any(e['type'] == 'job.started' for e in events):
                    break
            if caller.poll() is not None:
                raise AssertionError('Harness caller exited before delayed job started')
            time.sleep(.02)
        else:
            raise AssertionError('delayed job did not start')
        caller.kill()
        caller.wait(timeout=2)
        attempts = {'count': 0}
        def fake(_gateway,_route,messages,_cap,_timeout,_key,_tools):
            context = json.dumps(messages)
            assert 'RESTART_MARKER_83' in context
            attempts['count'] += 1
            if attempts['count'] == 1:
                raise RuntimeError('temporary provider failure')
            if 'AFTER_READ_MARKER_44' not in context:
                if native:
                    message = {'role':'assistant','content':'',
                        'tool_calls':[{'id':'read_call_1','type':'function',
                            'function':{'name':'mcp__workspace_coding__read_workspace_file',
                                        'arguments':json.dumps({'path':'note.txt'})}}]}
                    finish = 'tool_calls'
                else:
                    message = {'role':'assistant','content':json.dumps({
                        'name':'mcp__workspace_coding__read_workspace_file',
                        'arguments':{'path':'note.txt'}})}
                    finish = 'stop'
            else:
                message = {'role':'assistant', 'content':
                           'Recovered RESTART_MARKER_83; read AFTER_READ_MARKER_44.'}
                finish = 'stop'
            return {'choices':[{'message':message, 'finish_reason':finish}],
                    'usage':{}}
        resumed_config = dict(config, complete=fake)
        resumed = RunAPI(root, run_agent, resumed_config,
                         recovery_engine=resume_delayed_job)
        assert resumed.status(run_id)['state'] == 'reconciliation_required'
        assert resumed.resume(run_id)['state'] in ('recovering', 'succeeded')
        while time.monotonic() < deadline:
            status = resumed.status(run_id)
            if status['state'] == 'reconciliation_required':
                break
            time.sleep(.05)
        assert status['state'] == 'reconciliation_required', status
        assert attempts['count'] == 1
        assert resumed.resume(run_id)['state'] in ('recovering', 'succeeded')
        while time.monotonic() < deadline:
            status = resumed.status(run_id)
            if status['state'] in ('succeeded', 'failed', 'reconciliation_required'):
                break
            time.sleep(.05)
        assert status['state'] == 'succeeded', status
        assert attempts['count'] == 3
        assert 'AFTER_READ_MARKER_44' in status['receipt']['answer']
        assert [row['tool'] for row in status['receipt']['tool_call_summary']] == [
            'run_workspace_job', 'read_workspace_file']
        events, state = journal.read()
        kinds = [e['type'] for e in events]
        assert kinds.count('job.started') == 1
        assert kinds.count('job.succeeded') == 1
        assert kinds.count('tool.result_delivered') == 2
        assert kinds.count('run.succeeded') == 1
        assert resumed.resume(run_id)['state'] == 'succeeded'
    finally:
        if caller.poll() is None:
            caller.kill()
            caller.wait(timeout=2)


def test_recovery_refuses_checkpoint_without_proven_job_attempt(tmp_path):
    from project_agent import run_agent, resume_delayed_job
    from harness_core.jobs import write_job_continuation
    config = {'gateway': 'http://provider', 'route': '/fake-model.gguf',
              'expected_model': 'fake:1b',
              'provider': {'schema': 'harness-direct-provider/1',
                           'route': '/fake-model.gguf', 'model': 'fake:1b',
                           'context_length': 8192, 'output_limit': 512}}
    api = RunAPI(tmp_path, run_agent, config, recovery_engine=resume_delayed_job)
    task = {'schema': SCHEMA, 'request_id': 'unproven', 'prompt': 'run job'}
    run_id = api.submit(task)['run_id']
    with api.connect() as db:
        db.execute("UPDATE runs SET state='running' WHERE id=?", (run_id,))
    recorder = RunRecorder(tmp_path / 'journals', run_id)
    recorder.emit('run.started', payload={})
    recorder.emit('model.started', model_step_id='model-1', payload={})
    recorder.emit('model.completed', model_step_id='model-1',
                  payload={'finish_reason': 'tool_calls'})
    digest = 'a' * 64
    recorder.emit('tool.proposed', tool_call_id='tool-1',
                  payload={'name': 'run_workspace_job', 'argument_digest': digest})
    recorder.emit('tool.validated', tool_call_id='tool-1', payload={})
    recorder.emit('tool.approved', tool_call_id='tool-1',
                  approval_id='profile-workspace_coding', payload={})
    recorder.emit('tool.executing', tool_call_id='tool-1', payload={})
    write_job_continuation(tmp_path / 'journals', run_id, {
        'schema': 'harness-job-continuation/1', 'run_id': run_id,
        'job_id': 'unstarted-job', 'tool_call_id': 'tool-1',
        'job_name': 'trial', 'job_timeout_s': 2,
        'route': '/fake-model.gguf', 'model': 'fake:1b',
        'prompt': 'run job', 'messages': [], 'assistant_message': {},
        'max_tokens': 512, 'prior_tool_calls': [], 'prior_steps': [],
        'prior_model_calls': []})
    restarted = RunAPI(tmp_path, run_agent, config,
                       recovery_engine=resume_delayed_job)
    assert restarted.status(run_id)['state'] == 'reconciliation_required'
    restarted.resume(run_id)
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        status = restarted.status(run_id)
        if status['state'] == 'reconciliation_required':
            break
        time.sleep(.02)
    assert status['state'] == 'reconciliation_required'
    assert 'never started' in status['receipt']['message']
    assert [e['type'] for e in restarted.events(run_id)['events']].count('job.started') == 0


def test_cancel_and_reconnect_keep_peer_input_isolated(tmp_path):
    def unexpected_dispatch(**kwargs):
        pytest.fail("reconnect must not start a new execution")

    api = RunAPI(tmp_path, unexpected_dispatch, {})
    tasks = [dict(schema=SCHEMA, request_id=name, prompt="same task")
             for name in ("turn-a", "turn-b")]
    first, second = [api.submit(task)["run_id"] for task in tasks]
    assert first != second
    packet = dict(schema=SCHEMA, request_id="steer-b", mode="steer", content="peer marker")
    api.input(second, packet)
    assert api.cancel(first)["state"] == "cancelled"

    resumed = RunAPI(tmp_path, unexpected_dispatch, {})
    for task, run in zip(reversed(tasks), (second, first)):
        assert resumed.submit(task)["run_id"] == run
    assert resumed.status(first)["state"] == "cancelled"
    assert resumed.status(first)["pending_inputs"] == []
    assert resumed.status(second)["state"] == "queued"
    assert resumed.input(second, packet)["pending_inputs"] == ["steer-b"]
