"""Exercise the actual production workflow shell using fake HTTP and sleep."""
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import pytest

@pytest.mark.parametrize("states,expected_calls,success",[
    (["COMPLETE"],1,True),
    (["ADMISSION_DEFERRED","COMPLETE"],2,True),
    (["ADMISSION_DEFERRED"]*3,3,False),
    (["DEFERRED_AFTER_CALL","COMPLETE"],1,False),
    (["HTTP_FAILURE","COMPLETE"],1,False),
    (["PARTIAL"],1,False),
    (["ALREADY_ATTEMPTED"],1,False),
    (["ALREADY_COMPLETE"],1,True),
    (["OUTSIDE_WINDOW"],1,True),
    (["NETWORK_FAILED","COMPLETE"],2,True),
    (["NETWORK_FAILED","NETWORK_FAILED"],2,False),
    (["AUTH_FAILED","COMPLETE"],1,False),
    (["ADMISSION_DEFERRED","NETWORK_FAILED","COMPLETE"],3,True),
])
def test_daily_archive_workflow_admission_retry(tmp_path,states,expected_calls,success):
    root=Path(__file__).resolve().parents[1]
    workflow=(root/".github/workflows/daily-krx-archive.yml").read_text()
    shell=textwrap.dedent(workflow.split("        run: |\n")[-1])
    shell=shell.replace("/tmp/nova-daily.json",str(tmp_path/"result.json"))
    fake=tmp_path/"curl"
    fake.write_text("#!"+sys.executable+"\n"+textwrap.dedent("""
        import json,os,sys
        from pathlib import Path
        args=sys.argv[1:]
        if '--get' in args:
            print(json.dumps({'value':'synthetic-token'}))
        elif '-X' not in args:
            print('405',end='')
        else:
            counter=Path(os.environ['TEST_COUNTER'])
            n=int(counter.read_text()) if counter.exists() else 0
            counter.write_text(str(n+1))
            state=json.loads(os.environ['TEST_STATES'])[n]
            if state=='HTTP_FAILURE':
                sys.exit(22)
            body={'state':state,'orders_enabled':False}
            if state in ('COMPLETE','ALREADY_COMPLETE'):
                body.update(state='COMPLETE' if state=='COMPLETE' else 'ALREADY_ATTEMPTED',missing_days=[],unexpected_days=[],latest_day='20261207')
            if state=='PARTIAL':
                body.update(missing_days=['20261207'],unexpected_days=[],latest_day='20261204')
            if state in ('NETWORK_FAILED','AUTH_FAILED'):
                body.update(state='FAILED',error='PROVIDER_RESPONSE_UNAVAILABLE',provider_failure={'category':'NETWORK_ERROR' if state=='NETWORK_FAILED' else 'AUTH_DENIED'},provider_calls_attempted=1,missing_days=['20261207'])
            if state=='DEFERRED_AFTER_CALL':
                body.update(state='ADMISSION_DEFERRED',provider_calls_attempted=1)
            Path(args[args.index('-o')+1]).write_text(json.dumps(body))
        """))
    fake.chmod(0o700)
    sleep=tmp_path/"sleep"
    sleep.write_text("#!/bin/sh\nexit 0\n")
    sleep.chmod(0o700)
    counter=tmp_path/"count"
    env=dict(os.environ,PATH=str(tmp_path)+os.pathsep+os.environ['PATH'],
             TEST_COUNTER=str(counter),TEST_STATES=json.dumps(states),
             ACTIONS_ID_TOKEN_REQUEST_TOKEN="synthetic",ACTIONS_ID_TOKEN_REQUEST_URL="https://invalid.example")
    result=subprocess.run(["bash","-c",shell],env=env,capture_output=True,text=True,timeout=10)
    assert (result.returncode==0)==success,result.stdout+result.stderr
    assert int(counter.read_text())==expected_calls
