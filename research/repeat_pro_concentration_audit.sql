-- NOVA repeat-PRO historical coverage audit; research only.
-- 3/7/14 CALENDAR-day windows, not exchange-session windows.
-- Only signal dates exist in these tables; do not infer returns.
WITH pro AS (
 SELECT symbol, to_date(day,'YYYYMMDD') AS d
 FROM public.nova_energy_pro_research_20261127
), gaps AS (
 SELECT symbol,d,d-lag(d) OVER(PARTITION BY symbol ORDER BY d) AS gap_days
 FROM pro
), yearly AS (
 SELECT extract(year FROM d)::int AS year,count(*) AS signals,
 count(DISTINCT symbol) AS symbols,
 count(*) FILTER(WHERE gap_days BETWEEN 1 AND 3) AS repeat3,
 count(*) FILTER(WHERE gap_days BETWEEN 1 AND 7) AS repeat7,
 count(*) FILTER(WHERE gap_days BETWEEN 1 AND 14) AS repeat14,
 count(DISTINCT symbol) FILTER(WHERE gap_days BETWEEN 1 AND 7) AS repeat7_symbols
 FROM gaps GROUP BY 1
), per_symbol AS (
 SELECT symbol,count(*) FILTER(WHERE gap_days BETWEEN 1 AND 7) AS repeats
 FROM gaps GROUP BY symbol
), checks AS (
 SELECT (SELECT count(*) FROM pro) AS pro_rows,
 (SELECT count(*) FROM (SELECT DISTINCT symbol,d FROM pro) u) AS pro_unique,
 (SELECT count(*) FROM public.nova_energy_pro_research_20261127 p
 WHERE NOT EXISTS (SELECT 1 FROM public.nova_energy_research_20261127 e WHERE e.day=p.day AND e.symbol=p.symbol)) AS pro_outside_energy,
 (SELECT count(*) FROM public.nova_energy_research_20261127 e
 WHERE NOT EXISTS (SELECT 1 FROM public.nova_atr_chart_dates_20261127 a WHERE a.day=e.day AND a.symbol=e.symbol)) AS energy_outside_atr
), concentration AS (
 SELECT count(*) AS symbols,count(*) FILTER(WHERE repeats>0) AS repeated_symbols,
 sum(repeats) AS repeat7_events,max(repeats) AS max_repeat_per_symbol,
 (SELECT sum(repeats) FROM (SELECT repeats FROM per_symbol ORDER BY repeats DESC LIMIT 3) top3) AS top3_repeat_events
 FROM per_symbol
)
SELECT jsonb_build_object(
 'window_unit','calendar_days',
 'coverage_checks',to_jsonb(checks),
 'yearly',COALESCE((SELECT jsonb_agg(to_jsonb(y) ORDER BY year) FROM yearly y),'[]'::jsonb),
 'concentration',to_jsonb(concentration),
 'returns_verified',false,
 'independent_forward_verified',false,
 'strategy_adoption','HOLD'
) AS audit FROM checks CROSS JOIN concentration;
