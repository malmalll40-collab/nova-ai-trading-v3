# ATR retest filter extension: 600 stocks, recent three years
Actual local replay, 729 observed dates, pinned stock ZIP SHA256 b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753. Original 400 stocks plus disjoint ranks 201–300 per market. 5865 anchors, 2214 touches, 511 retests (351 original + 160 new). Same dates, not independent time holdout. First rebound close >= S+1 ATR, quiet retest volume <=0.8 times mean volume from touch to first qualifying rebound inclusive, retest low >= first-leg minimum low+0.1 ATR. Features evaluated at retest close; ONLY next-open and second-confirmation next-open entries reported, not same-bar limit. Existing 20-bar exit, fixed target/new stop, 15/30bp each side unchanged. Local JSON SHA256 0ef5143382f6eb4dd95e92fa179d61037fcec3c3a42fb87cc439188d29e5132c. Three new focused tests, 13 local tests passed.
| Method | Filter | Resolved | Net % | Stress % | Unknown exit |
|---|---|---:|---:|---:|---:|
| Next open | Base |424|0.761|0.459|14|
| Next open | Strength |153|1.100|0.797|2|
| Next open | Quiet |193|0.296|-0.004|5|
| Next open | Higher low |293|1.085|0.782|6|
| Next open | Quiet/higher |166|0.580|0.278|3|
| Next open | All |57|1.830|1.525|1|
| Second confirm | Base |254|0.826|0.524|6|
| Second confirm | Strength |92|1.517|1.213|3|
| Second confirm | Quiet |126|0.532|0.231|2|
| Second confirm | Higher low |186|0.799|0.497|3|
| Second confirm | Quiet/higher |114|0.756|0.454|1|
| Second confirm | All |38|2.132|1.826|1|
Original/new panel next-open stress: base +0.487/+0.396; strength +0.134/+2.607; higher low +0.581/+1.230; all +1.069/+2.514 (39/18 trades). Second-confirm stress: base +0.616/+0.330; strength +0.655/+2.708 (67/25); all +1.154/+3.475 (27/11). Strength next-open loss <=-10% 0.65% vs baseline 2.83%; worst -10.99% vs -20.81%. Strength second-confirm 3.26% vs 5.51%; worst -13.18% vs -21.34%. All-three second-confirm large loss share 7.89%; not safer despite higher mean. Unresolved exits excluded from completed metrics; sensitivity lower bound in report. 5-Core/PPS exact dated benchmark and lane eligibility not yet aligned, no claim of hybrid validation. Keep research-only; no signal changes, provider calls or operational deployment.