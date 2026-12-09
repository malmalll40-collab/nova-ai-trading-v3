"""Offline candidate: vectorize first ten SWING technical BUY flags only.
Uses existing rank/summary functions, chronological boundaries and fees.
Not enabled in server. Recheck parity whenever engine.py or signal_stats.py changes.
"""
import math
import numpy as np
import pandas as pd
from engine import Config,WARMUP,vote_row
from signal_stats import signal_performance,TECHNICAL_ROLES,TRAIN_FRACTION,MIN_TRAIN,MIN_VALIDATION,_summary,_rank_metric
from quality_validation import HORIZON

def technical_buy_matrix(f):
    cols=("Open","Close","ema12","ema26","ema20","ema50","macd","macd_s","rsi","p_high20","p_low20","ret5","ret20","vol_ratio","ret1","bb_lo","bb_hi","hi50","lo50")
    if not f.columns.is_unique or any(k not in f for k in cols):return None
    try:
        if any(not pd.api.types.is_numeric_dtype(f[k]) or pd.api.types.is_bool_dtype(f[k]) or pd.api.types.is_complex_dtype(f[k]) for k in cols):return None
        a={k:f[k].to_numpy(dtype=float) for k in cols}
    except (TypeError,ValueError,OverflowError):return None
    p=a["Close"]
    if not np.isfinite(p).all() or (p<=0).any():return None
    # _comp returns zero for nonfinite values. For direct comparisons preserve
    # the original signed difference, even on inconsistent threshold fixtures.
    def comp(v,t):return np.isfinite(v)&(v>t)
    def difference(x,y):return x&~y
    with np.errstate(divide="ignore",invalid="ignore",over="ignore"):
        return np.column_stack((
            comp(a["ema12"]/a["ema26"]-1,.003),
            comp(a["ema20"]/a["ema50"]-1,.003*1.6),
            comp((a["macd"]-a["macd_s"])/p,.003*.30),
            (a["rsi"]>=53)&(a["rsi"]<=73),
            difference(p>a["p_high20"],p<a["p_low20"]),
            comp(a["ret5"],.012),comp(a["ret20"],.035),
            (a["vol_ratio"]>1.4)&comp(a["ret1"],.002),
            difference(p<a["bb_lo"],p>a["bb_hi"]),
            difference(p>a["hi50"],p<a["lo50"]),
        ))

def signal_performance_fast(features: pd.DataFrame, cfg: Config) -> dict:
    """No future data relative to each historical candle is used for its BUY role.

    This is per-symbol research only; latest votes are NOT claimed as proven
    profitable and the display never overrides the NOVA final action.
    """
    if cfg.mode not in HORIZON:
        raise ValueError('지원하지 않는 분석 모드입니다.')
    h = HORIZON[cfg.mode]
    n = len(features)
    if n < WARMUP + h + 3:
        raise ValueError('매수 조건 검증에 사용할 완료봉이 부족합니다.')
    split = max(WARMUP + h + 1, min(n-h-1, int(n*TRAIN_FRACTION)))
    if cfg.mode != '스윙':
        return signal_performance(features,cfg)
    buy = technical_buy_matrix(features)
    if buy is None:
        return signal_performance(features,cfg)
    _, votes, _, _ = vote_row(features.iloc[-1],cfg.mode,cfg)
    names = [v.role for v in votes[:TECHNICAL_ROLES]]
    events: list[dict[str, list[float]]] = [dict(train=[], validation=[]) for _ in range(TECHNICAL_ROLES)]
    next_allowed = {segment: [WARMUP-1]*TECHNICAL_ROLES for segment in ('train','validation')}
    latest_active = [j for j, active in enumerate(buy[-1]) if active]
    opens=features['Open'].to_numpy(dtype=float)
    closes=features['Close'].to_numpy(dtype=float)

    # Rows in [split-h,split) are deliberately embargoed: their outcome could
    # cross into the validation period and contaminate training results.
    for i in range(WARMUP-1, n):
        if i+h >= n:  # do not score incomplete future candles
            continue
        if i+h < split:
            segment = 'train'
        elif i >= split:
            segment = 'validation'
        else:
            continue  # training/validation embargo gap
        entry = float(opens[i+1])
        settle = float(closes[i+h])
        if not (math.isfinite(entry) and math.isfinite(settle) and entry > 0 and settle > 0):
            continue
        # Same convention as quality_comparison: simplified round-trip fee.
        net_pct = (settle/entry - 1)*100 - 2*cfg.cost_bps/100
        for j, active in enumerate(buy[i]):
            if active and i >= next_allowed[segment][j]:
                events[j][segment].append(net_pct)
                next_allowed[segment][j] = i + h + 1

    ranked=[]
    for j, name in enumerate(names):
        train = _summary(events[j]['train'])
        val = _summary(events[j]['validation'])
        ready_train = train['samples'] >= MIN_TRAIN
        # Outcome evaluated on chronological tail, not a future forecast.
        ready_val = val['samples'] >= MIN_VALIDATION
        row = {
            'id': f'{j+1:02d}', 'name': name,
            'active_now': j in latest_active,
            'train': train, 'validation': val,
            'train_sufficient': ready_train,
            'validation_sufficient': ready_val,
            'validation_positive': ready_val and val['mean_net_pct'] is not None and val['mean_net_pct'] > 0 and val['hit_pct'] > 50 and (val['wilson_lower_pct'] or 0) >= 40,
        }
        ranked.append(row)

    ranked.sort(key=lambda x: (x['train_sufficient'],) + _rank_metric(x), reverse=True)
    selected = next((r for r in ranked if r['train_sufficient'] and r['train']['mean_net_pct'] > 0), None)
    selected_validated = bool(selected and selected['validation_positive'])
    # Do not choose the validation leader after seeing the holdout outcomes.
    result = {
        'method': '첫 70% 선택 / 최근 30% 검증 / 구간 간 결과 embargo / 다음 봉 시가 진입 / 미래 완료봉 종가 청산 / 왕복 비용 반영',
        'mode': cfg.mode,
        'horizon_bars': h,
        'train_fraction': TRAIN_FRACTION,
        'min_train': MIN_TRAIN,
        'min_validation': MIN_VALIDATION,
        'latest_completed_bar': str(features.index[-1]),
        'selected_id': selected['id'] if selected else None,
        'selected_name': selected['name'] if selected else None,
        'selected_validation_positive': selected_validated,
        'selected_active_now': bool(selected and selected['active_now']),
        'roles': ranked,
        'active_buy_roles': sum(r['active_now'] for r in ranked),
        'limitations': ('개별 조건 충족 상태에서 겹치지 않도록 간격을 둔 가상 진입 관찰값이며 실제 신호 체결 이력·상승 확률이 아닙니다. '
                        '같은 종목·장세, 인접 역할, 거래비용, 데이터 길이 및 다중 비교에 영향을 받습니다. '
                        '여러 조건 중 훈련 구간 1개를 고르고 최근 구간에서 확인한 탐색적 결과입니다. '
                        '손절·목표가·과거 재무정보·호가·슬리피지·실거래 수수료/세금은 별도 검증이 필요합니다.'),
    }
    return result
