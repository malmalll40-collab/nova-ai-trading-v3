"""Display-only summary of the latest eligible KRX archive. No provider or job calls."""
from datetime import datetime
from zoneinfo import ZoneInfo

from forward_shadow import daily_archive
from nova_aae_precision_runtime_readback import unpack_stock


def _decode(row):
    day, body, digest, count, summary = row
    if (summary.get('day') != day or summary.get('complete') is not True
            or summary.get('source') != 'KRX_OFFICIAL'):
        raise ValueError('incomplete archive')
    payload = daily_archive.verify(bytes(body), digest, day)
    stocks, indices = unpack_stock(payload, day)
    if len(stocks) != count:
        raise ValueError('inconsistent row count')
    changes = [int(str(r['CMPPREVDD_PRC']).replace(',', ''))
               for service in ('stk_bydd_trd', 'ksq_bydd_trd')
               for r in payload[service]['OutBlock_1']]
    counts = [sum(d > 0 for d in changes), changes.count(0), sum(d < 0 for d in changes)]
    return indices, counts


def project(rows, eligible):
    if not rows or rows[0][0] not in eligible:
        raise ValueError('no published data')
    day = rows[0][0]
    indices, counts = _decode(rows[0])
    previous, prior = None, {}
    i = eligible.index(day)
    if i and len(rows) > 1 and rows[1][0] == eligible[i-1]:
        prior, _ = _decode(rows[1])
        previous = rows[1][0]
    return dict(day=day, eligible=eligible[-1], previous=previous, counts=counts,
                indices={k: dict(close=float(v), change=float((v/prior[k]-1)*100)
                                 if k in prior else None) for k, v in indices.items()})


def read_snapshot(dsn):
    import psycopg
    if not dsn:
        raise ValueError('storage unavailable')
    _, eligible, _ = daily_archive.publication_scope(datetime.now(ZoneInfo('Asia/Seoul')))
    if not eligible:
        raise ValueError('no published sessions')
    with psycopg.connect(dsn, connect_timeout=4) as db:
        db.execute('SET TRANSACTION READ ONLY')
        db.execute("SET LOCAL statement_timeout='4s'")
        rows = db.execute(
            'SELECT day,body,digest,stock_rows,summary FROM nova_krx_daily_v1.daily '
            'WHERE day <= %s ORDER BY day DESC LIMIT 2', (eligible[-1],)
        ).fetchall()
    return project(rows, eligible)
