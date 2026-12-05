from nova_aae_recovery import *
import tempfile
def self_test():
    r=dict(version='NOVA-AAE-SELECTED-WALK-V1',first_day='20240101',last_day='20241101',market_days=10,input_provenance=dict(projection_sha='a'*64,archive_manifest_sha='b'*64,raw_rows=100),live_promotion_authorized=False,orders_enabled=False,retrospective_only=True,independent_future_verified=False)
    p=dict(version='NOVA-AAE-CHAMPION-REVIEW-V1',input_sha256=sha(canonical(r)),scope=dict(first_day=r['first_day'],last_day=r['last_day'],market_days=10,slots=20),live_promotion_authorized=False,orders_enabled=False)
    e=dict(sequence=1,previous_sha256=None,payload=p);head=sha(canonical(e));e['sha256']=head
    files={'review.json':canonical(e),'selected_walk.json':canonical(r)}
    m=dict(version=VERSION,scope='RESEARCH_RECORD_ONLY',review_sha256=head,report_sha256=p['input_sha256'],members={k:sha(v) for k,v in files.items()},code_commit='c'*40,code_blobs={k:'d'*40 for k in CODE_PATHS},source_pins=r['input_provenance'])
    files['manifest.json']=canonical(m);anchor=sha(files['manifest.json'])
    with tempfile.TemporaryDirectory() as td:
        out=Path(td)/'restore.zip'
        def write(data):
            with zipfile.ZipFile(out,'w') as z:
                for k,v in data.items():z.writestr(k,v)
        write(files);assert verify(out,head,anchor)['live_rollback_authorized'] is False
        for bad in (dict(files,extra=b'x'),{**files,'selected_walk.json':files['selected_walk.json']+b' '}, {**files,'manifest.json':files['manifest.json']+b' '}):
            write(bad)
            try:verify(out,head,anchor)
            except ValueError:pass
            else:raise AssertionError('corrupted bundle accepted')
        write(files)
        try:verify(out,'0'*64,anchor)
        except ValueError:pass
        else:raise AssertionError('wrong external anchor accepted')
    print('AAE_RECOVERY_OK')
if __name__=='__main__':self_test()
