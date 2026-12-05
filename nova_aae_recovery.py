"""Offline research-record recovery; never activates a strategy or deletes data."""
import argparse, hashlib, json, re, zipfile
from pathlib import Path
VERSION='NOVA-AAE-RECOVERY-V1'
MEMBERS={'manifest.json','review.json','selected_walk.json'}
CODE_PATHS={'nova_aae_selected_walk.py','research_energy_pro/feature_bridge.py','research_energy_pro/pps.py','research_energy_pro/selector.py','nova_aae_champion_review.py'}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def valid_sha(x,n=64):return isinstance(x,str) and bool(re.fullmatch('[0-9a-f]{%d}'%n,x))
def verify(path,expected_review,expected_manifest):
    require(valid_sha(expected_review) and valid_sha(expected_manifest),'external anchors')
    with zipfile.ZipFile(path) as z:
        names=z.namelist();require(len(names)==len(MEMBERS) and set(names)==MEMBERS,'bundle inventory')
        require(all(0<x.file_size<=2*1024*1024 for x in z.infolist()),'bundle size')
        data={k:z.read(k) for k in MEMBERS}
    require(sha(data['manifest.json'])==expected_manifest,'manifest anchor')
    m=json.loads(data['manifest.json']);require(m['version']==VERSION and m['review_sha256']==expected_review and m['scope']=='RESEARCH_RECORD_ONLY','manifest identity')
    require(set(m['members'])==MEMBERS-{'manifest.json'} and all(m['members'][k]==sha(data[k]) for k in m['members']),'member hash')
    require(valid_sha(m['code_commit'],40) and set(m['code_blobs'])==CODE_PATHS and all(valid_sha(h,40) for h in m['code_blobs'].values()),'code pins')
    e=json.loads(data['review.json']);p=e['payload'];r=json.loads(data['selected_walk.json'])
    require(set(e)=={'sequence','previous_sha256','payload','sha256'} and e['sha256']==expected_review and sha(canonical({k:v for k,v in e.items() if k!='sha256'}))==expected_review,'review anchor')
    require(p['version']=='NOVA-AAE-CHAMPION-REVIEW-V1' and r['version']=='NOVA-AAE-SELECTED-WALK-V1' and sha(canonical(r))==p['input_sha256']==m['report_sha256'],'report binding')
    require(all(x['live_promotion_authorized'] is False and x['orders_enabled'] is False for x in (p,r)) and r['retrospective_only'] is True and r['independent_future_verified'] is False,'research only')
    require(p['scope']==dict(first_day=r['first_day'],last_day=r['last_day'],market_days=r['market_days'],slots=2*r['market_days']),'scope')
    require(m['source_pins']=={k:r['input_provenance'][k] for k in ('projection_sha','archive_manifest_sha','raw_rows')},'source pins')
    return dict(status='RESEARCH_RECORD_RESTORE_VERIFIED',review_sha256=expected_review,manifest_sha256=expected_manifest,report_sha256=m['report_sha256'],code_commit=m['code_commit'],source_files_included=False,code_contents_verified_by_bundle=False,full_data_restore_verified=False,live_rollback_authorized=False,live_promotion_authorized=False,orders_enabled=False)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('bundle');p.add_argument('--review',required=True);p.add_argument('--manifest',required=True);a=p.parse_args();print(json.dumps(verify(a.bundle,a.review,a.manifest),ensure_ascii=False))
