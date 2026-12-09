"""Read-only restoration of exact historical CSV members from Neon archive.
The reconstructed ZIP is not the original ZIP; verify member bytes, never
pretend that a new compression container has the original archive digest.
"""
import hashlib,io,zipfile
from collections import defaultdict
from pathlib import Path
import pandas as pd
import research_krx_archive as a
import nova_atr_reversal_research as replay
import nova_atr_forward_contract as f

MEMBERS={f'{m}_{y}.csv' for m in replay.MARKETS for y in range(2023,2027)}
ROLE='nova_atr_source_reader'
DATE_SHA='e59b8bbaf336f637bc99179608cca53834309ce07345c5918fdfe5e91295cfc6'

def decode_manifest(body,coverage,proof):
    m=a.manifest(bytes(body))
    if set(m['members'])!=MEMBERS or len(coverage)>a.MAX_COVERAGE or a.sha(bytes(coverage))!=m['coverage_sha256']:raise ValueError('COVERAGE')
    expected={name:(x['rows'],x['sha256']) for name,x in m['members'].items()}
    if len(proof)!=len(expected) or {n:(r,h) for n,r,h in proof}!=expected:raise ValueError('MEMBER_PROOF')
    return m

def restore_members(manifest,fetch,root):
    root=Path(root)
    if set(manifest['members'])!=MEMBERS:raise ValueError('MEMBERS')
    if any((root/n).exists() for n in MEMBERS):raise ValueError('DESTINATION_EXISTS')
    for name in sorted(MEMBERS):
        parts=sorted((x for x in manifest['chunks'] if x['source_member']==name),key=lambda x:x['month'])
        if not parts:raise ValueError('MEMBER_INCOMPLETE')
        h=hashlib.sha256();n=0
        with (root/name).open('xb') as out:
            for i,x in enumerate(parts):
                row=fetch(x['file'])
                if row is None or row[1:]!=(x['rows'],x['raw_sha256']):raise ValueError('CHUNK_METADATA')
                raw=a.chunk(bytes(row[0]),x)
                body=raw if not i else raw.split(b'\n',1)[1]
                h.update(body);out.write(body);n+=x['rows']
        ref=manifest['members'][name]
        if n!=ref['rows'] or h.hexdigest()!=ref['sha256']:raise ValueError('MEMBER_RECONSTRUCTION_HASH')
    return {n:manifest['members'][n]['sha256'] for n in sorted(MEMBERS)}

def read_members(root,manifest):
    frames={};chosen={};seen={}
    if set(manifest['members'])!=MEMBERS:raise ValueError('MEMBERS')
    for m in replay.MARKETS:
        parts=[];seen[m]=set();chosen[m]=None
        for name in sorted(n for n in MEMBERS if n.startswith(m+'_')):
            path=root/name
            if replay.sha(path)!=manifest['members'][name]['sha256']:raise ValueError('MEMBER_HASH')
            count=0
            for q in pd.read_csv(path,usecols=replay.COLS,dtype={'BAS_DD':str,'ISU_CD':str},chunksize=100000):
                if chosen[m] is None:chosen[m]=set(f.panel(q.loc[q.BAS_DD.eq(q.BAS_DD.min()),'ISU_CD']))
                count+=len(q);seen[m].update(q.BAS_DD.unique())
                parts.append(q[q.ISU_CD.isin(chosen[m])].rename(columns=dict(zip(replay.COLS,replay.NAMES))))
            if count!=manifest['members'][name]['rows']:raise ValueError('MEMBER_ROWS')
        f.verify_panel(m,chosen[m]);frames[m]=pd.concat(parts,ignore_index=True)
        if frames[m].duplicated(['day','code']).any():raise ValueError('DUPLICATE_CODE')
    days=sorted(seen['KOSPI'])
    if seen['KOSPI']!=seen['KOSDAQ'] or len(days)!=729 or a.sha(','.join(days).encode())!=DATE_SHA:raise ValueError('HISTORY_DATE_HASH')
    return frames,days,chosen

def begin_read_only_snapshot(db):
    db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')


def checked_manifest(db):
    if db.execute('SELECT current_database(),current_user').fetchone()!=('neondb',ROLE):raise ValueError('SOURCE_IDENTITY')
    for table in ('nova_energy_pro_archive_read.manifest','nova_energy_pro_archive_read.chunk','nova_energy_pro_archive_read.verified_member','nova_krx_daily_v1.daily'):
        if db.execute('SELECT has_table_privilege(current_user,%s,%s)',(table,'INSERT,UPDATE,DELETE,TRUNCATE')).fetchone()!=(False,):raise ValueError('SOURCE_WRITE_PRIVILEGE')
    rows=db.execute('SELECT body,coverage FROM nova_energy_pro_archive_read.manifest LIMIT 2').fetchall()
    if len(rows)!=1:raise ValueError('MANIFEST_COUNT')
    proof=db.execute('SELECT name,rows,sha FROM nova_energy_pro_archive_read.verified_member LIMIT 9').fetchall()
    return decode_manifest(*rows[0],proof)

def restore(dsn,root):
    import psycopg
    with psycopg.connect(dsn,connect_timeout=8) as db:
        begin_read_only_snapshot(db)
        db.execute("SET LOCAL statement_timeout='25s'")
        m=checked_manifest(db)
        def fetch(name):return db.execute('SELECT body,rows,raw_sha FROM nova_energy_pro_archive_read.chunk WHERE name=%s',(name,)).fetchone()
        restore_members(m,fetch,root)
    return read_members(root,m)
