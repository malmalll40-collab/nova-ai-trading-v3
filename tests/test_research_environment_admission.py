"""Exercise real research workflow shell gates with stub Python, no secrets or DB."""
from pathlib import Path
import os,subprocess
import pytest

ROOT=Path(__file__).resolve().parents[1]
W=ROOT/".github/workflows/nova-evolution-guarded-research.yml"

def shell(name):
    text=W.read_text().split("      - name: "+name+"\n",1)[1]
    body=text.split("        run: |\n",1)[1].split("      - name:",1)[0]
    return "\n".join(line[10:] for line in body.splitlines() if line.startswith("          "))

@pytest.mark.parametrize("name,flags,called",[
    ("Read-only depth outcome audit",{"NOVA_PAPER_DEPTH_AUDIT_ENABLED":"0"},False),
    ("Read-only depth outcome audit",{"NOVA_PAPER_DEPTH_AUDIT_ENABLED":"1"},True),
    ("Fresh audit and immutable challenger review",{"NOVA_PAPER_DEPTH_AUDIT_ENABLED":"1","NOVA_PAPER_CHALLENGER_REGISTRY_ENABLED":"0"},False),
    ("Fresh audit and immutable challenger review",{"NOVA_PAPER_DEPTH_AUDIT_ENABLED":"0","NOVA_PAPER_CHALLENGER_REGISTRY_ENABLED":"1"},False),
    ("Fresh audit and immutable challenger review",{"NOVA_PAPER_DEPTH_AUDIT_ENABLED":"1","NOVA_PAPER_CHALLENGER_REGISTRY_ENABLED":"1"},True),
])
def test_environment_gates(name,flags,called,tmp_path):
    stub=tmp_path/"python"
    stub.write_text('#!/bin/sh\nprintf "called\\n" > "$CALL_LOG"\nprintf "{}\\n"\n')
    stub.chmod(0o700)
    env=dict(os.environ,PATH=str(tmp_path)+os.pathsep+os.environ["PATH"],
        GITHUB_OUTPUT=str(tmp_path/"out"),RUNNER_TEMP=str(tmp_path),CALL_LOG=str(tmp_path/"call"),
        NOVA_PAPER_DEPTH_AUDIT_ENABLED="0",NOVA_PAPER_CHALLENGER_REGISTRY_ENABLED="0")
    env.update(flags)
    subprocess.run(["bash","-e","-c",shell(name)],env=env,check=True,timeout=5)
    assert (tmp_path/"call").exists()==called
    assert (tmp_path/"out").exists()==called

def test_job_admission_does_not_depend_on_environment_flags():
    for p in (W,ROOT/".github/workflows/nova-atr-guarded-research.yml"):
        raw=p.read_text()
        for block in raw.split("    runs-on:")[0:-1]:
            # only top-level job admission (four-space if).
            import re
            for condition in re.findall(r"^    if:.*(?:\n      [^\n]*)*",block,re.M):
                assert "vars." not in condition
    assert "github.event.workflow_run.conclusion == 'success'" in (ROOT/".github/workflows/nova-atr-guarded-research.yml").read_text()
    assert "steps.registry.outputs.report_ready == '1'" in W.read_text()
