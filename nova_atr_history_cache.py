"""Private, verified ATR history cache. No remote or database writes.
Use a dedicated persistent local runner directory, never a public CI cache.
"""
import os,stat,tempfile,time
from pathlib import Path
import nova_atr_history_restore as h
import research_krx_archive as a

def private_dir(root):
    p=Path(root);s=p.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode & 0o077:raise ValueError('PRIVATE_CACHE_REQUIRED')
    return p

def checked_files(path):
    p=private_dir(path)
    if {x.name for x in p.iterdir()}!=h.MEMBERS:raise ValueError('CACHE_INVENTORY')
    for x in p.iterdir():
        s=x.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode & 0o077 or s.st_nlink!=1:raise ValueError('PRIVATE_MEMBER_REQUIRED')
    return p

def load(dsn,root):
    import psycopg
    p=checked_files(private_dir(root)/a.MANIFEST_SHA)
    with psycopg.connect(dsn,connect_timeout=8) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ ONLY')
        db.execute("SET LOCAL statement_timeout='20s'")
        m=h.checked_manifest(db)
    return h.read_members(p,m)

def prewarm(dsn,root):
    root=private_dir(root);start=time.monotonic();dst=root/a.MANIFEST_SHA
    if dst.exists():
        frames,days,chosen=load(dsn,root);state='VERIFIED_CACHE_REUSED'
    else:
        # A failed restore remains isolated and is never published as a cache.
        with tempfile.TemporaryDirectory(prefix='.atr-stage-',dir=root) as tmp:
            stage=Path(tmp)/'members';stage.mkdir(mode=0o700)
            frames,days,chosen=h.restore(dsn,stage)
            for x in stage.iterdir():x.chmod(0o600)
            checked_files(stage)
            if dst.exists():raise ValueError('CACHE_CONCURRENT_PUBLISH')
            stage.rename(dst)
        state='VERIFIED_CACHE_CREATED'
    return dict(state=state,observed_sessions=len(days),panel_sizes={k:len(v) for k,v in chosen.items()},elapsed_seconds=round(time.monotonic()-start,3),provider_calls=0,orders_enabled=False,signal_authorized=False)
