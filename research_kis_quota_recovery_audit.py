"""Read-only, credential-free classification of shared KIS reservation evidence.
Never releases leases, initializes schema, authorizes provider calls or changes
activation. Missing lifecycle columns are treated as unknown, not as proof.
"""
from research_kis_shared_quota import UNDISPATCHED_GRACE_SECONDS

FIELDS=('kind','finished_at','research_claimed_at','research_dispatched_at',
        'foreground_claimed_at','foreground_dispatched_at')

def classify(rows,*,now,columns):
    columns=set(columns)
    if not {'kind','finished_at'}<=columns:
        return dict(state='SCHEMA_UNVERIFIED',recovery_authorized=False,orders_enabled=False)
    counts={k:dict(legacy_unknown=0,dispatch_unconfirmed=0,tracked_undispatched=0,
                   past_grace=0,inconsistent=0) for k in ('foreground','research')}
    for row in rows:
        if row.get('finished_at') is not None:continue
        kind=row.get('kind')
        if kind not in counts:
            return dict(state='SCHEMA_UNVERIFIED',recovery_authorized=False,orders_enabled=False)
        bucket=counts[kind]
        c=kind+'_claimed_at';d=kind+'_dispatched_at'
        if not {c,d}<=columns:
            bucket['legacy_unknown']+=1;continue
        claim=row.get(c);dispatch=row.get(d)
        if claim is None:
            bucket['inconsistent' if dispatch is not None else 'legacy_unknown']+=1;continue
        try:
            age=(now-claim).total_seconds()
            if age<0 or (dispatch is not None and not claim<=dispatch<=now):
                raise ValueError('TIMESTAMP')
        except (ValueError,TypeError,AttributeError,OverflowError):
            bucket['inconsistent']+=1;continue
        if dispatch is not None:
            bucket['dispatch_unconfirmed']+=1;continue
        bucket['tracked_undispatched']+=1
        if age>=UNDISPATCHED_GRACE_SECONDS:bucket['past_grace']+=1
    blocked=sum(v['legacy_unknown']+v['dispatch_unconfirmed']+v['inconsistent'] for v in counts.values())
    return dict(state='INDEPENDENT_COMPLETION_EVIDENCE_REQUIRED' if blocked else
                'TRACKED_REVIEW_REQUIRED' if any(v['tracked_undispatched'] for v in counts.values()) else 'NO_UNFINISHED_OBSERVED',
                counts=counts,lifecycle_columns_complete=set(FIELDS)<=columns,
                recovery_authorized=False,account_quota_verified=False,orders_enabled=False)

def inspect(dsn,*,connect=None):
    """One read-only transaction; fixed column allowlist; no IDs or values emitted."""
    if connect is None:
        import psycopg
        connect=psycopg.connect
    with connect(dsn,connect_timeout=5) as db:
        with db.cursor() as cur:
            cur.execute('SET TRANSACTION READ ONLY, ISOLATION LEVEL REPEATABLE READ')
            cur.execute("SET LOCAL statement_timeout = '3s'")
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='nova_kis_shared_quota_v1'")
            cols={r[0] for r in cur.fetchall()}
            if not {'kind','finished_at'}<=cols:
                return dict(state='SCHEMA_UNVERIFIED',recovery_authorized=False,orders_enabled=False)
            selected=[f for f in FIELDS if f in cols]
            cur.execute('SELECT clock_timestamp()')
            now=cur.fetchone()[0]
            cur.execute('SELECT '+','.join(selected)+' FROM public.nova_kis_shared_quota_v1 WHERE finished_at IS NULL LIMIT 101')
            rows=cur.fetchall()
            if len(rows)>100:
                return dict(state='AUDIT_LIMIT_EXCEEDED',recovery_authorized=False,orders_enabled=False)
            return classify([dict(zip(selected,r)) for r in rows],now=now,columns=cols)


def safe_inspect(dsn,*,reader=inspect):
    """Run existing recovery classifier at startup, never release a lease.

    Only fixed count fields and state are emitted, never DSN, lease IDs or
    raw database errors. A clean audit is not authorization to activate.
    """
    base=dict(recovery_authorized=False,account_quota_verified=False,
              db_write=False,provider_calls=0,orders_enabled=False)
    try:
        if not isinstance(dsn,str) or not dsn.strip():
            return dict(base,state='NOT_CONFIGURED')
        q=reader(dsn)
        state=q.get('state')
        if state in ('SCHEMA_UNVERIFIED','AUDIT_LIMIT_EXCEEDED'):
            return dict(base,state=state)
        if state not in ('INDEPENDENT_COMPLETION_EVIDENCE_REQUIRED',
                         'TRACKED_REVIEW_REQUIRED','NO_UNFINISHED_OBSERVED'):
            raise ValueError('STATE')
        counts={}
        for kind in ('foreground','research'):
            counts[kind]={}
            for key in ('legacy_unknown','dispatch_unconfirmed','tracked_undispatched','past_grace','inconsistent'):
                n=q['counts'][kind][key]
                if type(n) is not int or not 0<=n<=100:
                    raise ValueError('COUNT')
                counts[kind][key]=n
            if counts[kind]['past_grace']>counts[kind]['tracked_undispatched']:
                raise ValueError('COUNT')
        if type(q.get('lifecycle_columns_complete')) is not bool:
            raise ValueError('SCHEMA')
        total=sum(sum(n for k,n in v.items() if k!='past_grace') for v in counts.values())
        if total>100:
            raise ValueError('COUNT')
        blocked=sum(v['legacy_unknown']+v['dispatch_unconfirmed']+v['inconsistent'] for v in counts.values())
        expected=('INDEPENDENT_COMPLETION_EVIDENCE_REQUIRED' if blocked else
                  'TRACKED_REVIEW_REQUIRED' if total else 'NO_UNFINISHED_OBSERVED')
        if expected!=state:
            raise ValueError('STATE')
        return dict(base,state=state,counts=counts,unfinished_total=total,
                    lifecycle_columns_complete=q['lifecycle_columns_complete'])
    except Exception:
        return dict(base,state='AUDIT_UNAVAILABLE')
