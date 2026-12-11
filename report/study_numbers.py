"""Every number used in the final report and the findings summary, with the file it comes from.

Paths are relative to the original project folder. In this repository the `experiments/...` folders keep the
same names, the November `experiments/compact-*` folders are under `data/`, and `final-report.tex` is the
November report (not published; its numbers are in `data/compact-mid-measurement-20261128/`). Nothing here is
estimated: each value was read from the stored analysis outputs listed next to it (Dec 8, 2026).
"""

# One row per campaign, in the order it ran. workflows = rows scheduled; passed = workflows that passed
# every check; valid = workflows with a valid result under that campaign's rule; tokens = known tokens.
CAMPAIGNS = [
    # Nov 24-28 compact coding tiers: final-report/final-report.tex Table 1 (data in experiments/compact-*)
    dict(key='T1', name='Repair tier', short='Repair', date='Nov 24-28', domain='coding', kind='measurement',
         workflows=432, valid=432, passed=401, tokens=9_170_000, leader='small'),
    dict(key='T2', name='Implementation tier', short='Implement', date='Nov 28', domain='coding',
         kind='measurement', workflows=288, valid=288, passed=239, tokens=6_070_000, leader='small'),
    dict(key='T3', name='Mid tier (pre-registered)', short='Mid', date='Nov 28', domain='coding',
         kind='measurement', workflows=240, valid=240, passed=235, tokens=4_270_000, leader='small'),
    # experiments/ui-browser-measurement-20261204/review.md (budget table; 71 of 77 valid passed)
    dict(key='UI2', name='Browser measurement (UI-2)', short='Browser UI-2', date='Dec 4', domain='browser',
         kind='measurement', workflows=80, valid=77, passed=71, tokens=1_119_122 + 8_910_515 + 6_921_983,
         leader='small + Opus'),
    # experiments/coding-opus-tier-20261204/measurement/trials.csv
    dict(key='T4', name='Opus-planner coding tier', short='Opus planner', date='Dec 4', domain='coding',
         kind='measurement', workflows=256, valid=256, passed=230, tokens=4_195_913, leader='small + Opus'),
    # experiments/coding-frontier-tier-20261205/screen/trials.csv (3 workflows lost to an interruption)
    dict(key='F1', name='Coding frontier 1 (screen)', short='Frontier 1', date='Dec 6', domain='coding',
         kind='screen', workflows=126, valid=123, passed=95, tokens=2_654_502, leader='Opus'),
    # experiments/coding-frontier2-tier-20261206/{screen,rescreen,measurement-medium}/trials.csv
    dict(key='F2s', name='Coding frontier 2 (screen + re-screen)', short='Frontier 2', date='Dec 6-7',
         domain='coding', kind='screen', workflows=105 + 15, valid=117, passed=42 + 14,
         tokens=4_732_822 + 691_577, leader='Opus'),
    dict(key='F2m', name='Coding frontier 2 (measurement)', short='Frontier 2 meas.', date='Dec 7',
         domain='coding', kind='measurement', workflows=64, valid=64, passed=30, tokens=3_310_987, leader='Opus'),
    # experiments/browser-frontier-tier-20261207 run ledgers (Claude 8,942,396; Google 5,494,658)
    dict(key='UI3', name='Browser frontier UI-3 (screen)', short='Browser UI-3', date='Dec 7-8',
         domain='browser', kind='screen', workflows=45, valid=45, passed=44,
         tokens=5_160_530 + 3_781_866 + 5_494_658, leader='Opus'),
    # experiments/browser-frontier-ui4-20261208/screen/analysis.md (Claude 22,073,096; Google 3,488,111 known)
    dict(key='UI4', name='Browser frontier UI-4 (screen)', short='Browser UI-4', date='Dec 8',
         domain='browser', kind='screen', workflows=45, valid=36, passed=34, tokens=22_073_096 + 3_488_111,
         leader='Opus'),
]

TOTAL_WORKFLOWS = sum(c['workflows'] for c in CAMPAIGNS)          # 1,696
TOTAL_TOKENS = sum(c['tokens'] for c in CAMPAIGNS)                # about 92 million

# Headline contrasts: success of the pair minus the worker's solo, percentage points, 95% bootstrap CI over
# task instances. 'prereg' marks the pre-registered primary of that campaign.
CONTRASTS = [
    # final-report.tex RQ1 (pre-registered pooled primary, 36 instances)
    dict(label='Small planner, small coder', where='Coding, 3 tiers, 960 workflows', leader='small',
         est=1.9, lo=-3.2, hi=7.4, n_inst=36, prereg=True),
    # coding-opus-tier-20261204/review.md (small cross-model pair vs coder solo)
    dict(label='Small planner, small coder', where='Harder coding (Opus tier)', leader='small',
         est=-2.1, lo=-7.3, hi=4.2, n_inst=16, prereg=False),
    # ui-browser-measurement-20261204/review.md primary
    dict(label='Small or Opus leader, small worker', where='Browser forms (UI-2)', leader='small',
         est=-8.3, lo=-18.8, hi=0.0, n_inst=16, prereg=True),
    # coding-opus-tier-20261204/review.md primary
    dict(label='Opus planner, small coder', where='Harder coding (Opus tier)', leader='opus',
         est=-4.2, lo=-14.6, hi=6.2, n_inst=16, prereg=True),
    # coding-frontier2-tier-20261206/review.md measurement primary
    dict(label='Opus planner, small coder', where='Frontier coding (sqlmini, 1 family)', leader='opus',
         est=25.0, lo=8.3, hi=33.3, n_inst=4, prereg=True),
]
POOLED_ALL_SMALL = dict(est=0.0, lo=-4.6, hi=4.7, n_inst=52)      # UI-2 review: coding + browser, stratified

# Fast-model solo success and Opus solo success per campaign (passes, valid solos).
HEADROOM = [
    dict(short='Repair', fast=(65, 72), opus=None),            # 90.3% of 72 solos (6 configs x 12)
    dict(short='Implement', fast=(40, 48), opus=None),         # 83.3% of 48
    dict(short='Mid', fast=(47, 48), opus=None),               # 97.9% of 48
    dict(short='Browser UI-2', fast=(31, 32), opus=None),      # Hydrogen 15/16, Haiku 16/16
    dict(short='Opus planner', fast=(44, 48), opus=(15, 16)),  # Luna 13, Haiku 15, Hydrogen 16
    dict(short='Frontier 1', fast=(38, 51), opus=(16, 18)),    # 10/17, 16/17, 12/17
    dict(short='Frontier 2', fast=(13, 43), opus=(14, 15)),    # 0/14, 11/15, 2/14 (Haiku at the token cap)
    dict(short='Frontier 2*', fast=(25, 44), opus=(14, 15)),   # Haiku re-screened at 128K: 14/15
    dict(short='Browser UI-3', fast=(29, 30), opus=(15, 15)),
    dict(short='Browser UI-4', fast=(19, 21), opus=(15, 15)),  # 9 Hydrogen rows lost to Google quota
]

# Variance in 6x6 cell success explained by coder, planner and residual (final-report.tex RQ2).
ROLES = [dict(tier='Repair (432)', coder=77, planner=4, residual=19),
         dict(tier='Implementation (288)', coder=36, planner=17, residual=47)]

# Mid tier, low effort: success and median known tokens per workflow (final-report.tex Table 2), n = 48
# per row (96 for pairs).
MID_COST = [dict(cond='Direct (1 call)', success=100.0, tokens=10_564, seconds=14.6),
            dict(cond='Solo plan + code', success=97.9, tokens=20_862, seconds=23.0),
            dict(cond='Pair (2 models)', success=97.9, tokens=17_609, seconds=23.7)]

# Frontier 2 measurement, sqlmini r1-r4: passes out of 4 per coder and condition (review.md table).
# 'other' = plans by the two other small coders (8 workflows), shown as passes of 8.
FRONTIER2 = {
    'Luna': dict(solo=(0, 4), opus=(0, 4), other=(0, 8), direct=(0, 4)),
    'Hydrogen': dict(solo=(1, 4), opus=(3, 4), other=(7, 8), direct=(0, 4)),
    'Haiku': dict(solo=(2, 4), opus=(3, 4), other=(7, 8), direct=(4, 4)),
}

# Graded failures by cause (infrastructure losses excluded). Sources: final-report.tex failure analysis
# (T1-T3) and trials.csv failure_kind of each later campaign; frontier output_format = token allowance hit.
FAILURES = [
    dict(name='Tiers 1-3 (960)', wrong=54, cap=25, fmt=6),
    dict(name='Opus planner (256)', wrong=24, cap=0, fmt=2),
    dict(name='Frontier 1 (126)', wrong=16, cap=12, fmt=0),
    dict(name='Frontier 2 (105)', wrong=30, cap=30, fmt=0),
    dict(name='Frontier 2 meas. (64)', wrong=33, cap=1, fmt=0),
]

# Browser frontier screens: passes / valid solos per model.
BROWSER_FRONTIER = {
    'UI-3': dict(Hydrogen=(15, 15), Haiku=(14, 15), Opus=(15, 15)),
    'UI-4': dict(Hydrogen=(4, 6), Haiku=(15, 15), Opus=(15, 15)),
}

if __name__ == '__main__':
    print('workflows', TOTAL_WORKFLOWS, 'tokens', TOTAL_TOKENS)
    print('passed', sum(c['passed'] for c in CAMPAIGNS), 'valid', sum(c['valid'] for c in CAMPAIGNS))
