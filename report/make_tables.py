"""Write the LaTeX campaign table used by the paper and the summary (numbers from study_numbers.py)."""
from pathlib import Path

import study_numbers as N

HERE = Path(__file__).resolve().parent

KIND = {'measurement': 'measure', 'screen': 'screen'}
TASKS = {
    'T1': '4 fam., 12 inst.', 'T2': '4 fam., 8 inst.', 'T3': '4 fam., 16 inst.', 'UI2': '4 fam., 16 inst.',
    'T4': '4 fam., 16 inst.', 'F1': '6 fam., 18 inst.', 'F2s': '5 fam., 15 inst.', 'F2m': '1 fam., 4 inst.',
    'UI3': '5 fam., 15 inst.', 'UI4': '5 fam., 15 inst.',
}
NAMES = {
    'T1': 'Repair', 'T2': 'Implementation', 'T3': 'Mid (pre-reg.)', 'UI2': 'Browser forms (UI-2)',
    'T4': 'Opus planner', 'F1': 'Coding frontier 1', 'F2s': 'Coding frontier 2', 'F2m': 'Frontier 2 measure',
    'UI3': 'Browser frontier 1 (UI-3)', 'UI4': 'Browser frontier 2 (UI-4)',
}


def fmt_tokens(t):
    return f'{t / 1e6:.1f}M'


def campaign_rows():
    lines = []
    for c in N.CAMPAIGNS:
        dom = 'C' if c['domain'] == 'coding' else 'B'
        lines.append(f"{NAMES[c['key']]} & {c['date']} & {dom} & {KIND[c['kind']]} & {TASKS[c['key']]} & "
                     f"{c['workflows']:,} & {c['valid']:,} & {c['passed']:,} & {fmt_tokens(c['tokens'])}\\\\")
    passed = sum(c['passed'] for c in N.CAMPAIGNS)
    valid = sum(c['valid'] for c in N.CAMPAIGNS)
    lines.append('\\midrule')
    lines.append(f"\\textbf{{All campaigns}} & Nov 24--Dec 8 & & & & \\textbf{{{N.TOTAL_WORKFLOWS:,}}} & "
                 f"\\textbf{{{valid:,}}} & \\textbf{{{passed:,}}} & \\textbf{{{fmt_tokens(N.TOTAL_TOKENS)}}}\\\\")
    return '\n'.join(lines).replace('-', '--').replace('----', '--').replace('pre--reg', 'pre-reg') \
        .replace('UI--', 'UI-')


if __name__ == '__main__':
    head = ('\\begin{tabular}{@{}llcllrrrr@{}}\n\\toprule\n'
            'Campaign & Dates & & Kind & Tasks & Wf. & Valid & Pass & Tokens\\\\\n\\midrule\n')
    body = head + campaign_rows() + '\n\\bottomrule\n\\end{tabular}\n'
    for sub in ('ieee', 'summary'):
        (HERE / sub).mkdir(exist_ok=True)
        (HERE / sub / 'tab-campaigns.tex').write_text(body, encoding='utf-8')
    print(body)
