"""Fail-closed source/runtime identity check for forward research V1.
Only research entrypoints should call this; never blocks production scans.
Known successful CI environment pinned explicitly, not a supply-chain attestation.
"""
from hashlib import sha1,sha256
from pathlib import Path
from importlib.metadata import version
import json,platform

POLICY_REF='4871953e8d023bdfb327c66965f4ccbe5e184c60'
LOCK_REF='96224329e377e34187022c933ed275d3be295777'
SEED_INPUT_SHA='dc3cc02c5e87177707a49a469757f6c5a823442056b681a69102c8cf11de8e99'
PANEL_SHA='e75f1d992899b7e44dab9422800c78b71212169e0b095a2938f906dc4c648f2d'
# Git blob IDs from verified repository files. Compare bytes, not mtime or a
# self-reported commit string. Policy engine/quality/segments/outcome unchanged
# from POLICY_REF; later breadth module adds only diagnostic attribution.
FILES={
    'engine.py':'6b492d0dc43b020b33cf7f45d7861a161785a0a9',
    'signal_quality.py':'b9818ea6dcda6a09f23ca7708466a5c90a35031a',
    'nova_official_contiguous_segments.py':'557e0722d4f34d276003c61edd5a92c8d2e9d1d9',
    'nova_official_panel_breadth.py':'56679396f649b32b9a76e79fdeaa32d220a9e29e',
    'nova_official_market_nonoverlap.py':'1abec515d8f3ebf1ed430e44c4db2c34c89e6f00',
    'nova_official_swing_input.py':'59a61f496de10bcb47d6c5fa7642258cdc69011e',
    'krx_calendar_verified.py':'90ddc19c6638a137b4cb4251a009db31c85a960d',
    'krx_publication.py':'df2451861cb47b63f297618c19f4ef8ae6e6b1b6',
}
PYTHON='3.12.16'
PACKAGES={
    'numpy':'2.5.5','pandas':'2.3.3','exchange-calendars':'4.13.4',
    'korean-lunar-calendar':'0.4.0','python-dateutil':'4.0.0',
    'pytz':'2026.6','tzdata':'2026.6','pyluach':'2.3.0','toolz':'1.2.0',
}
ROOT=Path(__file__).resolve().parent

def git_blob(raw):
    return sha1(('blob '+str(len(raw))+'\0').encode()+raw).hexdigest()

def check_sources(root=ROOT):
    root=Path(root)
    for path,wanted in FILES.items():
        target=root/path
        if not target.is_file() or target.is_symlink() or git_blob(target.read_bytes())!=wanted:
            raise ValueError('FROZEN_SOURCE_MISMATCH:'+path)
    return dict(FILES)

def check_runtime():
    if platform.python_version()!=PYTHON:raise ValueError('FROZEN_PYTHON_MISMATCH')
    for name,wanted in PACKAGES.items():
        if version(name)!=wanted:raise ValueError('FROZEN_PACKAGE_MISMATCH:'+name)
    return dict(python=PYTHON,packages=dict(PACKAGES))

def verify(root=ROOT):
    manifest=dict(policy_ref=POLICY_REF,lock_ref=LOCK_REF,files=check_sources(root),
                  runtime=check_runtime(),seed_input_sha256=SEED_INPUT_SHA,panel_sha256=PANEL_SHA)
    encoded=json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()
    return dict(state='FROZEN_POLICY_IDENTITY_OK',manifest=manifest,
                identity_sha256=sha256(encoded).hexdigest(),
                full_environment_attested=False,prospective_qualified=False,
                signal_authorized=False,orders_enabled=False)

def verify_seed(report):
    if report.get('asof')!='20261204' or report.get('sessions')!=650 or report.get('symbols')!=60 or report.get('archive_integrity_verified') is not True or report.get('input_sha256')!=SEED_INPUT_SHA or report.get('panel_sha256')!=PANEL_SHA:
        raise ValueError('FROZEN_SEED_MISMATCH')
    return True

if __name__=='__main__':
    print(json.dumps(verify(),allow_nan=False))
