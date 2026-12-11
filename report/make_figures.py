"""Figures for the CSCI 680 final report and findings summary (vector PDF plus PNG preview).

Run from the repository root:  python report/make_figures.py [name-substring ...]   (needs matplotlib)
Every value comes from study_numbers.py. Diagrams are drawn in inch coordinates at their printed size.
Colors: model identity (validated categorical slots 1-4), role pair (validated green/gold), neutral chrome.
"""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon, Circle, Rectangle

import study_numbers as N

OUT = Path(__file__).resolve().parent / 'figures'
OUT.mkdir(exist_ok=True)

# ---------------------------------------------------------------- style
INK, INK2, INK3 = '#191919', '#5f6368', '#8a8f8c'
GRID, AXIS, SURFACE = '#e7e7e7', '#c2c2c2', '#ffffff'
PANEL, PANEL2, LINE = '#f5f7f6', '#eef1ef', '#d5dbd8'
WM_GREEN, WM_GOLD = '#115740', '#b9975b'
CODER, PLANNER = '#1f8a66', '#c99a2e'                     # validated role pair
MODEL = {'Opus': '#257de0', 'Haiku': '#f47230', 'Hydrogen': '#00b894', 'Luna': '#f2a600'}   # slots 1-4
GOOD, BAD, NEUTRAL = '#0aac23', '#dc3c3d', '#8a8f8c'      # status: benefit / worse / no change
FAST = '#4a4f4c'                                           # pooled fast-model solos (de-emphasis ink)

plt.rcParams.update({
    'font.family': 'Arial', 'font.size': 7.5, 'pdf.fonttype': 42, 'ps.fonttype': 42,
    'axes.edgecolor': AXIS, 'axes.linewidth': 0.8, 'axes.labelcolor': INK2, 'axes.titlesize': 8,
    'xtick.color': INK2, 'ytick.color': INK2, 'xtick.major.size': 0, 'ytick.major.size': 0,
    'xtick.labelsize': 7, 'ytick.labelsize': 7, 'text.color': INK, 'savefig.dpi': 300,
    'legend.frameon': False, 'legend.fontsize': 7,
})


def canvas(w, h):
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis('off')
    return fig, ax


def box(ax, x, y, w, h, title=None, body=None, fc=PANEL, ec=LINE, lw=0.8, r=0.06, title_color=INK,
        title_size=7.6, body_size=6.6, body_color=INK2, align='center', bar=None, gap=0.035):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f'round,pad=0,rounding_size={r}', fc=fc, ec=ec, lw=lw))
    if bar:  # accent strip on the left edge
        ax.add_patch(FancyBboxPatch((x, y), 0.055, h, boxstyle=f'round,pad=0,rounding_size={min(r, 0.025)}',
                                    fc=bar, ec='none'))
    cx = x + w / 2 if align == 'center' else x + 0.11
    ha = 'center' if align == 'center' else 'left'
    if title and body:
        ax.text(cx, y + h / 2 + gap, title, ha=ha, va='bottom', fontsize=title_size, weight='bold', color=title_color)
        ax.text(cx, y + h / 2 - gap, body, ha=ha, va='top', fontsize=body_size, color=body_color, linespacing=1.25)
    elif title:
        ax.text(cx, y + h / 2, title, ha=ha, va='center', fontsize=title_size, weight='bold', color=title_color,
                linespacing=1.2)


def arrow(ax, p, q, color=INK3, lw=1.0, style='-|>', ms=7, rad=0.0, shrink=0):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=ms, color=color, lw=lw,
                                 connectionstyle=f'arc3,rad={rad}', shrinkA=shrink, shrinkB=shrink,
                                 capstyle='round', joinstyle='round'))


def label(ax, x, y, s, size=6.4, color=INK2, ha='left', va='center', weight='normal', **kw):
    ax.text(x, y, s, fontsize=size, color=color, ha=ha, va=va, weight=weight, **kw)


def text_width(ax, s, size, weight='normal'):
    """Printed width of a string in inches (measured with the renderer)."""
    fig = ax.figure
    t = ax.text(0, 0, s, fontsize=size, weight=weight)
    w = t.get_window_extent(renderer=fig.canvas.get_renderer()).width / fig.dpi
    t.remove()
    return w


def pill(ax, x, y, s, fc, tc='white', size=6.0, h=0.17, anchor='center'):
    w = text_width(ax, s, size, 'bold') + 0.16
    if anchor == 'left':
        x = x + w / 2
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle=f'round,pad=0,rounding_size={h / 2}',
                                fc=fc, ec='none'))
    ax.text(x, y, s, ha='center', va='center', fontsize=size, color=tc, weight='bold')
    return w


def save(fig, name):
    fig.savefig(OUT / f'{name}.pdf', bbox_inches=None)
    fig.savefig(OUT / f'{name}.png', bbox_inches=None, dpi=220)
    plt.close(fig)
    print('wrote', name)


# ---------------------------------------------------------------- diagram 1: the question
def fig_concept():
    W, H = 7.16, 1.86
    fig, ax = canvas(W, H)
    ys, yp, bh = 1.3, 0.5, 0.38           # lane centres, lane box height
    box(ax, 0.05, 0.12, 1.18, 1.62, 'Same task', 'a code contract or\na website goal;\nsame limits on time,\ntokens and turns',
        fc=PANEL2, ec=LINE)
    box(ax, 5.06, 0.12, 1.02, 1.62, 'Same grader', 'hidden tests or a\nsite-state oracle;\nno model grades', fc=PANEL2,
        ec=LINE)
    box(ax, 6.2, 0.12, 0.91, 1.62, 'Outcome', 'pass or fail\ntokens used\nactive time', fc='white', ec=WM_GREEN, lw=1.0,
        title_color=WM_GREEN)
    for y, name in ((ys, 'SOLO BASELINE'), (yp, 'LEADER / WORKER PAIR')):
        label(ax, 1.43, y + bh / 2 + 0.1, name, size=6.0, color=INK3, weight='bold')
    box(ax, 1.43, ys - bh / 2, 3.38, bh, 'One model does everything', None, fc='white', ec=LINE, title_size=7.4)
    label(ax, 3.12, ys - bh / 2 - 0.1, 'plans if asked, then writes the code or acts in the browser', ha='center',
          size=6.0)
    box(ax, 1.43, yp - bh / 2, 1.55, bh, 'Leader model', None, fc='white', ec=MODEL['Opus'], lw=1.1, title_size=7.4)
    box(ax, 3.26, yp - bh / 2, 1.55, bh, 'Worker model', None, fc='white', ec=LINE, title_size=7.4)
    label(ax, 2.205, yp - bh / 2 - 0.1, 'writes the plan or gives orders', ha='center', size=6.0)
    label(ax, 4.035, yp - bh / 2 - 0.1, 'writes the code or clicks and types', ha='center', size=6.0)
    for y in (ys, yp):
        arrow(ax, (1.25, y), (1.41, y))
        arrow(ax, (4.83, y), (5.04, y))
    arrow(ax, (3.0, yp), (3.24, yp), color=MODEL['Opus'], lw=1.2)
    arrow(ax, (6.08, 0.93), (6.18, 0.93))
    save(fig, 'fig1-concept')


# ---------------------------------------------------------------- diagram 2: harness architecture
def fig_harness():
    W, H = 7.16, 2.0
    fig, ax = canvas(W, H)
    top, h = 0.98, 0.94                  # upper row
    lo_y, lo_h = 0.06, 0.78              # lower row
    box(ax, 0.05, top, 1.22, h, None, None, fc=PANEL, ec=LINE)
    label(ax, 0.16, top + h - 0.15, '1  Frozen plan', size=7.4, color=INK, weight='bold')
    label(ax, 0.16, top + h - 0.3, 'tasks, conditions, limits\nand run order; SHA-256\nrecorded before the\nfirst model call',
          va='top', size=6.2, linespacing=1.3)
    box(ax, 1.45, top, 1.32, h, None, None, fc=PANEL, ec=LINE)
    label(ax, 1.56, top + h - 0.15, '2  Run controller', size=7.4, color=INK, weight='bold')
    label(ax, 1.56, top + h - 0.3, 'queue and time windows;\nrequest and token caps;\nusage gauge and provider\npauses; runs unattended',
          va='top', size=6.2, linespacing=1.3)
    # account VM with one chip per CLI
    vx, vw = 2.95, 1.86
    box(ax, vx, lo_y, vw, top + h - lo_y, None, None, fc='white', ec=WM_GREEN, lw=1.0)
    label(ax, vx + 0.11, top + h - 0.15, '3  Account VM (Ubuntu)', size=7.4, color=WM_GREEN, weight='bold')
    label(ax, vx + 0.11, top + h - 0.3, 'fresh home for every call, memory off,\nno native file, shell or web tools',
          va='top', size=6.0, linespacing=1.25)
    chips = [('Codex CLI', 'GPT-6 Luna', MODEL['Luna']), ('Claude Code', 'Claude Haiku 5.5 and Opus 5.5', MODEL['Opus']),
             ('Antigravity CLI', 'Gemini 4 Hydrogen', MODEL['Hydrogen'])]
    for i, (cli, model, color) in enumerate(chips):
        y = 1.0 - i * 0.42
        box(ax, vx + 0.12, y, vw - 0.24, 0.34, None, None, fc=PANEL, ec=LINE, r=0.05, bar=color)
        label(ax, vx + 0.26, y + 0.225, cli, size=6.6, color=INK, weight='bold')
        label(ax, vx + 0.26, y + 0.095, model, size=6.0)
    gx, gw = 4.99, 1.2
    box(ax, gx, top, gw, h, None, None, fc=PANEL, ec=LINE)
    label(ax, gx + 0.1, top + h - 0.15, '4a  Coding grader', size=7.2, color=INK, weight='bold')
    label(ax, gx + 0.1, top + h - 0.3, 'Python in a WASI\nsandbox; no network;\nfixed instruction\nbudget', va='top',
          size=6.0, linespacing=1.25)
    box(ax, gx, lo_y, gw, lo_h, None, None, fc=PANEL, ec=LINE)
    label(ax, gx + 0.1, lo_y + lo_h - 0.15, '4b  Browser VM', size=7.2, color=INK, weight='bold')
    label(ax, gx + 0.1, lo_y + lo_h - 0.3, 'real Chromium site,\nno internet; oracle\nreads the saved state',
          va='top', size=6.0, linespacing=1.25)
    lx = 6.37
    box(ax, lx, lo_y, W - lx - 0.05, top + h - lo_y, None, None, fc='white', ec=LINE)
    label(ax, lx + 0.1, top + h - 0.15, '5  Ledger', size=7.2, color=INK, weight='bold')
    label(ax, lx + 0.1, top + h - 0.3, 'every token\ncounted;\nmissing usage\nstops the run;\nbootstrap\nanalysis',
          va='top', size=6.0, linespacing=1.3)
    yu, yl = top + h / 2, lo_y + lo_h / 2
    arrow(ax, (1.29, yu), (1.43, yu))
    arrow(ax, (2.79, yu), (2.93, yu))
    arrow(ax, (vx + vw + 0.02, yu), (gx - 0.02, yu))
    arrow(ax, (vx + vw + 0.02, yl), (gx - 0.02, yl))
    arrow(ax, (gx + gw + 0.02, yu), (lx - 0.02, yu))
    arrow(ax, (gx + gw + 0.02, yl), (lx - 0.02, yl))
    ax.add_patch(FancyBboxPatch((0.05, lo_y), 2.72, lo_h, boxstyle='round,pad=0,rounding_size=0.06', fc=PANEL2,
                                ec='none'))
    label(ax, 0.16, lo_y + lo_h - 0.15, 'Safety and accounting rules', size=7.0, color=INK, weight='bold')
    rules = ['model-written code never runs on the host', 'paid only through flat-rate subscriptions',
             'a call with no usage counters is never replayed']
    for i, r in enumerate(rules):
        yy = lo_y + lo_h - 0.33 - i * 0.15
        ax.add_patch(Circle((0.2, yy), 0.022, fc=WM_GREEN, ec='none'))
        label(ax, 0.28, yy, r, size=6.1)
    save(fig, 'fig2-harness')


# ---------------------------------------------------------------- diagram 3: timeline of campaigns
def fig_timeline():
    W, H = 7.16, 2.12
    fig, ax = canvas(W, H)
    y0 = 1.06
    ax.plot([0.12, 7.04], [y0, y0], color=AXIS, lw=1.0, solid_capstyle='round')
    items = [  # x, date, title, workflows, outcome, status, domain, side
        (0.55, 'Nov 24-28', 'Coding tiers 1-3', '960 workflows', 'pairs = solo', 'same', 'coding', 1),
        (1.55, 'Dec 4', 'Browser forms', '80 workflows', 'pairs worse', 'worse', 'browser', -1),
        (2.55, 'Dec 4', 'Opus as planner', '256 workflows', 'no gain', 'same', 'coding', 1),
        (3.58, 'Dec 6', 'Coding frontier 1', '126 workflows', 'too easy', 'easy', 'coding', -1),
        (4.6, 'Dec 6-7', 'Coding frontier 2', '184 workflows', '+25 pp, 1 family', 'gain', 'coding', 1),
        (5.62, 'Dec 7-8', 'Browser frontier 1', '45 workflows (UI-3)', 'too easy', 'easy', 'browser', -1),
        (6.6, 'Dec 8', 'Browser frontier 2', '45 workflows (UI-4)', 'too easy', 'easy', 'browser', 1),
    ]
    status_color = {'same': NEUTRAL, 'worse': BAD, 'gain': GOOD, 'easy': '#a9aeab'}
    bw, bh = 1.0, 0.74
    for x, date, title, n, outcome, status, domain, side in items:
        dc = WM_GREEN if domain == 'coding' else WM_GOLD
        by = y0 + 0.14 if side > 0 else y0 - 0.14 - bh
        bx = min(max(x - bw / 2, 0.05), W - bw - 0.05)
        ax.plot([x, x], [y0, by if side > 0 else by + bh], color=AXIS, lw=0.8, zorder=1)
        ax.add_patch(Circle((x, y0), 0.05, fc=dc, ec='white', lw=1.5, zorder=3))
        box(ax, bx, by, bw, bh, None, None, fc='white', ec=LINE, r=0.05)
        ax.add_patch(FancyBboxPatch((bx + 0.012, by + bh - 0.04), bw - 0.024, 0.028,
                                    boxstyle='round,pad=0,rounding_size=0.014', fc=dc, ec='none'))
        label(ax, bx + 0.08, by + bh - 0.15, date.upper(), size=5.6, color=INK3, weight='bold')
        label(ax, bx + 0.08, by + bh - 0.3, title, size=6.7, color=INK, weight='bold')
        label(ax, bx + 0.08, by + bh - 0.44, n, size=5.9)
        pill(ax, bx + 0.08, by + 0.13, outcome, status_color[status], size=5.6, h=0.15, anchor='left')
    for i, (name, color) in enumerate([('coding campaign', WM_GREEN), ('browser campaign', WM_GOLD)]):
        ax.add_patch(Circle((0.12 + i * 1.05, 0.06), 0.035, fc=color, ec='none'))
        label(ax, 0.2 + i * 1.05, 0.06, name, size=6.0)
    save(fig, 'fig3-timeline')


# ---------------------------------------------------------------- diagram 4: frontier procedure
def fig_frontier_method():
    W, H = 7.16, 1.94
    fig, ax = canvas(W, H)
    y, h = 0.78, 1.0
    box(ax, 0.05, y, 1.42, h, None, None, fc=PANEL, ec=LINE)
    label(ax, 0.15, y + h - 0.16, '1  Screen', size=7.2, color=INK, weight='bold')
    label(ax, 0.15, y + h - 0.32, '3 instances per family;\neach fast model alone\n(s = fast passes);\nOpus alone\n(o = Opus passes)',
          va='top', size=6.1, linespacing=1.25)
    cx, cy = 2.05, y + h / 2
    ax.add_patch(Polygon([(cx - 0.45, cy), (cx, cy + 0.42), (cx + 0.45, cy), (cx, cy - 0.42)], closed=True,
                         fc='white', ec=WM_GREEN, lw=1.0))
    label(ax, cx, cy + 0.07, 'Band rule', size=7.0, color=WM_GREEN, weight='bold', ha='center')
    label(ax, cx, cy - 0.09, 'pre-registered', size=5.9, ha='center')
    # one row per outcome; the coding screens had 9 fast solos per family, the browser screens 6
    outcomes = [('too easy: dropped', 's ≥ 5 of 9', 's ≥ 3 of 6', '#a9aeab'),
                ('Opus fails too: dropped', 'o = 0 of 3', 'o = 0 of 3', '#a9aeab'),
                ('medium band', 's = 2-4, o ≥ 1', 's = 1-2, o ≥ 1', CODER),
                ('hard band', 's ≤ 1, o ≥ 1', 's = 0, o ≥ 1', WM_GREEN)]
    tb, c1, c2, c3 = 2.7, 2.82, 3.92, 4.62
    label(ax, c2, y + h + 0.05, 'CODING', size=5.6, color=INK3, weight='bold')
    label(ax, c3, y + h + 0.05, 'BROWSER', size=5.6, color=INK3, weight='bold')
    rows = []
    for i, (text, cod, brw, color) in enumerate(outcomes):
        yy = y + h - 0.12 - i * 0.255
        rows.append(yy)
        ax.add_patch(FancyBboxPatch((tb, yy - 0.08), 0.05, 0.16, boxstyle='round,pad=0,rounding_size=0.02',
                                    fc=color, ec='none'))
        label(ax, c1, yy, text, size=6.3, color=INK, weight='bold')
        label(ax, c2, yy, cod, size=6.1)
        label(ax, c3, yy, brw, size=6.1)
    arrow(ax, (1.49, cy), (1.58, cy))
    arrow(ax, (2.52, cy), (2.66, cy))
    # bracket that joins the two band rows and feeds the measurement
    bx = 5.4
    ax.plot([bx - 0.06, bx, bx, bx - 0.06], [rows[2] + 0.06, rows[2] + 0.06, rows[3] - 0.06, rows[3] - 0.06],
            color=INK3, lw=0.9, solid_joinstyle='round')
    mid = (rows[2] + rows[3]) / 2
    mx = 5.56
    arrow(ax, (bx, mid), (mx - 0.02, mid))
    box(ax, mx, y, 0.76, h, None, None, fc=PANEL, ec=LINE)
    label(ax, mx + 0.08, y + h - 0.16, '2  Measure', size=7.2, color=INK, weight='bold')
    label(ax, mx + 0.08, y + h - 0.32, '4 new\ninstances per\nband family:\nsolo vs\nOpus-led', va='top', size=6.1,
          linespacing=1.25)
    dx = 6.42
    box(ax, dx, y, W - dx - 0.05, h, None, None, fc='white', ec=WM_GREEN, lw=1.0)
    label(ax, dx + 0.08, y + h - 0.16, '3  Decide', size=7.2, color=WM_GREEN, weight='bold')
    label(ax, dx + 0.08, y + h - 0.32, 'benefit:\nCI above 0\n\nno useful\nbenefit:\nCI < +10 pp', va='top',
          size=6.1, linespacing=1.2)
    mx_end = mx + 0.76
    arrow(ax, (mx_end + 0.02, cy), (dx - 0.02, cy))
    label(ax, 0.05, 0.6, 'What the four screens found', size=6.8, color=INK, weight='bold')
    results = [('Coding frontier 1', 'both bands empty', '#a9aeab'),
               ('Coding frontier 2', '1 family in the medium band', CODER),
               ('Browser frontier 1 (UI-3)', 'both bands empty', '#a9aeab'),
               ('Browser frontier 2 (UI-4)', 'both bands empty', '#a9aeab')]
    cw = (W - 0.1 - 3 * 0.1) / 4
    for i, (name, res, color) in enumerate(results):
        x = 0.05 + i * (cw + 0.1)
        box(ax, x, 0.06, cw, 0.42, None, None, fc='white', ec=LINE, r=0.05, bar=color)
        label(ax, x + 0.14, 0.33, name, size=6.4, color=INK, weight='bold')
        label(ax, x + 0.14, 0.17, res, size=6.1)
    save(fig, 'fig4-frontier-method')


# ================================================================ charts
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MultipleLocator


def style_axes(ax, grid='x'):
    for side in ('top', 'right', 'left'):
        ax.spines[side].set_visible(False)
    ax.spines['bottom'].set_color(AXIS)
    ax.set_axisbelow(True)
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.6)
    ax.tick_params(length=0, pad=3)


def signed(v):
    return f'{v:+.1f}'.replace('+0.0', '0.0').replace('-', '\u2212')


def fig_forest():
    rows = list(N.CONTRASTS) + [dict(label='All small-model pairs, pooled', where='Coding and browser',
                                     leader='pooled', prereg=False, **N.POOLED_ALL_SMALL)]
    W, H = 7.16, 2.5
    fig = plt.figure(figsize=(W, H))
    left, right = 2.45, 1.62
    ax = fig.add_axes([left / W, 0.2, (W - left - right) / W, 0.7])
    style_axes(ax, grid='x')
    n = len(rows)
    ax.set_ylim(n - 0.45, -0.95)
    ax.set_xlim(-25, 40)
    ax.axvspan(-10, 10, color='#eff2f0', lw=0, zorder=0)
    ax.axvline(0, color='#9aa09c', lw=0.8, zorder=1)
    ax.text(0, -0.7, 'within \u00b110 pp: no useful effect', ha='center', va='center', fontsize=6.1, color=INK2,
            bbox=dict(boxstyle='square,pad=0.15', fc='#eff2f0', ec='none'), zorder=2)
    colors = {'small': FAST, 'opus': MODEL['Opus'], 'pooled': INK3}
    for i, r in enumerate(rows):
        c = colors[r['leader']]
        ax.plot([r['lo'], r['hi']], [i, i], color=c, lw=2.0, solid_capstyle='round', zorder=2)
        if r['leader'] == 'pooled':
            ax.scatter(r['est'], i, marker='D', s=46, color=c, edgecolor='white', lw=1.4, zorder=3)
        else:
            ax.scatter(r['est'], i, s=48, color=c, edgecolor='white', lw=1.6, zorder=3)
        ax.annotate(r['label'], xy=(0, i), xycoords=('axes fraction', 'data'), xytext=(-8, 4),
                    textcoords='offset points', ha='right', va='bottom', fontsize=7, weight='bold', color=INK)
        ax.annotate(r['where'], xy=(0, i), xycoords=('axes fraction', 'data'), xytext=(-8, 2),
                    textcoords='offset points', ha='right', va='top', fontsize=6.4, color=INK2)
        est = f"{signed(r['est'])} pp  [{signed(r['lo'])}, {signed(r['hi'])}]"
        sub = f"{r['n_inst']} task instances" + ('  \u00b7  pre-registered' if r['prereg'] else '')
        ax.annotate(est, xy=(1, i), xycoords=('axes fraction', 'data'), xytext=(10, 4), textcoords='offset points',
                    ha='left', va='bottom', fontsize=7, color=INK, weight='bold')
        ax.annotate(sub, xy=(1, i), xycoords=('axes fraction', 'data'), xytext=(10, 2), textcoords='offset points',
                    ha='left', va='top', fontsize=6.1, color=INK2)
    ax.axhline(n - 1.5, color=LINE, lw=0.6)
    ax.set_yticks([])
    ax.xaxis.set_major_locator(MultipleLocator(10))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: '0' if v == 0 else f'{v:+.0f}'.replace('-', '\u2212')))
    ax.set_xlabel('Pair success minus the worker\u2019s solo success (percentage points, 95% CI)', fontsize=6.8,
                  color=INK2, labelpad=4)
    handles = [Line2D([], [], marker='o', color=FAST, lw=2, ms=6, mec='white', mew=1.2, label='small-model leader'),
               Line2D([], [], marker='o', color=MODEL['Opus'], lw=2, ms=6, mec='white', mew=1.2,
                      label='Opus leader (planner)'),
               Line2D([], [], marker='D', color=INK3, lw=2, ms=5, mec='white', mew=1.2, label='pooled estimate')]
    fig.legend(handles=handles, loc='upper left', bbox_to_anchor=(left / W, 0.995), ncol=3, handlelength=1.8,
               columnspacing=1.6, fontsize=6.6)
    save(fig, 'fig5-forest')


def fig_headroom():
    rows = N.HEADROOM
    W, H = 3.5, 2.75
    fig = plt.figure(figsize=(W, H))
    ax = fig.add_axes([0.27, 0.13, 0.69, 0.74])
    style_axes(ax, grid='x')
    n = len(rows)
    ax.set_ylim(n - 0.4, -0.6)
    ax.set_xlim(0, 104)
    ax.axvline(50, color=INK2, lw=0.9, ls=(0, (3, 2)), zorder=1)
    ax.text(49, -0.48, 'goal for a hard tier:\nfast models below 50%', ha='right', va='top', fontsize=5.9,
            color=INK2, linespacing=1.15)
    for i, r in enumerate(rows):
        f = 100 * r['fast'][0] / r['fast'][1]
        if r['opus']:
            o = 100 * r['opus'][0] / r['opus'][1]
            ax.plot([f, o], [i, i], color='#cfd4d1', lw=2.2, solid_capstyle='round', zorder=1)
            ax.scatter(o, i, s=34, color=MODEL['Opus'], edgecolor='white', lw=1.4, zorder=3)
        ax.scatter(f, i, s=34, color=FAST, edgecolor='white', lw=1.4, zorder=4)
        ax.text(f - 3.2, i, f'{f:.0f}%', ha='right', va='center', fontsize=6.1,
                color=INK if f < 60 else INK2, weight='bold' if f < 60 else 'normal')
    ax.set_yticks(range(n))
    names = [r['short'].replace('Frontier 2*', 'Frontier 2 (128K)') for r in rows]
    ax.set_yticklabels(names, fontsize=6.6, color=INK)
    ax.xaxis.set_major_locator(MultipleLocator(25))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v:.0f}%'))
    ax.set_xlabel('Solo success rate', fontsize=6.8, color=INK2, labelpad=3)
    handles = [Line2D([], [], marker='o', ls='', color=FAST, ms=5.5, mec='white', mew=1, label='fast models alone'),
               Line2D([], [], marker='o', ls='', color=MODEL['Opus'], ms=5.5, mec='white', mew=1,
                      label='Opus alone')]
    fig.legend(handles=handles, loc='upper left', bbox_to_anchor=(0.02, 0.995), ncol=2, handletextpad=0.3,
               columnspacing=1.2, fontsize=6.4)
    save(fig, 'fig6-headroom')


def fig_roles():
    W, H = 3.5, 1.32
    fig = plt.figure(figsize=(W, H))
    ax = fig.add_axes([0.3, 0.2, 0.67, 0.56])
    style_axes(ax, grid=None)
    ax.spines['bottom'].set_visible(False)
    parts = [('coder', CODER, 'which model writes the code'), ('planner', PLANNER, 'which model writes the plan'),
             ('residual', '#dfe3e0', 'everything else')]
    for i, r in enumerate(N.ROLES):
        x = 0
        for key, color, _ in parts:
            v = r[key]
            ax.barh(i, v, left=x, height=0.5, color=color, edgecolor='white', lw=1.5)
            if v >= 12:
                ax.text(x + v / 2, i, f'{v}%', ha='center', va='center', fontsize=6.8, weight='bold',
                        color='white' if key != 'residual' else INK2)
            else:
                ax.annotate(f'{v}%', xy=(x + v / 2, i - 0.25), xytext=(0, 4), textcoords='offset points',
                            ha='center', va='bottom', fontsize=6.4, color=INK, weight='bold')
            x += v
    ax.set_ylim(1.55, -0.6)
    ax.set_xlim(0, 100)
    ax.set_yticks(range(len(N.ROLES)))
    ax.set_yticklabels([r['tier'] for r in N.ROLES], fontsize=6.6, color=INK)
    ax.set_xticks([])
    handles = [Rectangle((0, 0), 1, 1, fc=c, ec='none', label=lab) for _, c, lab in parts]
    fig.legend(handles=handles, loc='upper left', bbox_to_anchor=(0.01, 0.995), ncol=3, handlelength=0.9,
               handleheight=0.9, handletextpad=0.35, columnspacing=0.9, fontsize=6.0)
    fig.text(0.3, 0.05, 'share of the variation in success between model combinations', fontsize=6.0,
             color=INK2)
    save(fig, 'fig7-roles')


def fig_mid_cost():
    W, H = 3.5, 1.32
    fig = plt.figure(figsize=(W, H))
    rows = N.MID_COST
    labels = ['Direct, no plan', 'Solo: plan + code', 'Pair: 2 models']
    colors = [WM_GREEN, '#b9bfbb', '#b9bfbb']
    panels = [('Passed', 'success', lambda v: f'{v:.0f}%' if v == 100 else f'{v:.1f}%', 100),
              ('Median tokens', 'tokens', lambda v: f'{v / 1000:.1f}K', 24000),
              ('Median time', 'seconds', lambda v: f'{v:.1f} s', 27)]
    x0, pw, gap = 0.3, 0.205, 0.035
    for k, (title, key, fmt, xmax) in enumerate(panels):
        ax = fig.add_axes([x0 + k * (pw + gap), 0.06, pw, 0.76])
        style_axes(ax, grid=None)
        ax.spines['bottom'].set_visible(False)
        for i, r in enumerate(rows):
            ax.barh(i, r[key], height=0.56, color=colors[i], edgecolor='none')
            inside = r[key] > 0.55 * xmax
            ax.text(r[key] - xmax * 0.03 if inside else r[key] + xmax * 0.03, i, fmt(r[key]),
                    ha='right' if inside else 'left', va='center', fontsize=6.2, weight='bold',
                    color='white' if (inside and i == 0) else INK)
        ax.set_xlim(0, xmax)
        ax.set_ylim(2.5, -0.5)
        ax.set_xticks([])
        ax.set_yticks(range(3))
        ax.set_yticklabels(labels if k == 0 else [], fontsize=6.4, color=INK)
        ax.set_title(title, fontsize=6.7, color=INK2, loc='left', pad=3, weight='bold')
    save(fig, 'fig8-mid-cost')


def fig_frontier2():
    W, H = 3.5, 1.72
    fig, ax = canvas(W, H)
    cols = [('solo', 'Own plan\n(solo)'), ('opus', 'Opus\nplan'), ('other', 'Other small\nmodel\u2019s plan'),
            ('direct', 'No plan\n(1 call)')]
    coders = ['Luna', 'Hydrogen', 'Haiku']
    x_label, x0, cw = 0.05, 0.72, 0.69
    y_top, rh = 1.2, 0.36
    for j, (_, head) in enumerate(cols):
        label(ax, x0 + j * cw + cw / 2, H - 0.2, head, size=6.2, color=INK2, ha='center', weight='bold',
              linespacing=1.1)
    for i, coder in enumerate(coders):
        y = y_top - i * rh
        ax.add_patch(FancyBboxPatch((x_label, y - 0.06), 0.04, 0.12, boxstyle='round,pad=0,rounding_size=0.015',
                                    fc=MODEL[coder], ec='none'))
        label(ax, x_label + 0.09, y, coder, size=6.8, color=INK, weight='bold')
        for j, (key, _) in enumerate(cols):
            passed, total = N.FRONTIER2[coder][key]
            per_row = 4
            nrow = total // per_row
            d = 0.085
            cx = x0 + j * cw + 0.09
            for k in range(total):
                rr, cc = divmod(k, per_row)
                yy = y + (0.05 if nrow == 2 else 0) - rr * 0.1
                filled = k < passed
                ax.add_patch(Circle((cx + cc * d, yy), 0.031, fc=MODEL[coder] if filled else 'white',
                                    ec=MODEL[coder] if filled else '#b7bcb9', lw=0.9))
            label(ax, cx + 4 * d + 0.03, y, f'{passed}/{total}', size=6.2, color=INK, ha='left')
        if i < len(coders) - 1:
            ax.plot([x_label, W - 0.05], [y - rh / 2, y - rh / 2], color=GRID, lw=0.6)
    ax.add_patch(Circle((x0 + 0.03, 0.08), 0.028, fc=INK3, ec=INK3, lw=0.9))
    label(ax, x0 + 0.09, 0.08, 'passed', size=6.0)
    ax.add_patch(Circle((x0 + 0.63, 0.08), 0.028, fc='white', ec='#b7bcb9', lw=0.9))
    label(ax, x0 + 0.69, 0.08, 'failed', size=6.0)
    label(ax, W - 0.05, 0.08, 'sqlmini family, 4 new instances', size=6.0, ha='right', color=INK3)
    save(fig, 'fig9-frontier2')


def fig_failures():
    rows = N.FAILURES
    W, H = 3.5, 1.72
    fig = plt.figure(figsize=(W, H))
    ax = fig.add_axes([0.3, 0.1, 0.57, 0.68])
    style_axes(ax, grid=None)
    ax.spines['bottom'].set_visible(False)
    parts = [('cap', '#e24d8b', 'hit the output-token limit'), ('wrong', '#6f7572', 'wrong answer'),
             ('fmt', '#c9cdca', 'malformed or other')]
    for i, r in enumerate(rows):
        tot = r['wrong'] + r['cap'] + r['fmt']
        x = 0
        for key, color, _ in parts:
            v = 100 * r[key] / tot
            if v == 0:
                continue
            ax.barh(i, v, left=x, height=0.56, color=color, edgecolor='white', lw=1.5)
            if v >= 14:
                ax.text(x + v / 2, i, f'{v:.0f}%', ha='center', va='center', fontsize=6.2, weight='bold',
                        color='white' if key != 'fmt' else INK)
            x += v
        ax.text(102, i, f'{tot}', ha='left', va='center', fontsize=6.3, color=INK)
    ax.text(102, -0.72, 'failures', ha='left', va='center', fontsize=5.9, color=INK2)
    ax.set_xlim(0, 100)
    ax.set_ylim(len(rows) - 0.45, -0.95)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r['name'] for r in rows], fontsize=6.4, color=INK)
    ax.set_xticks([])
    handles = [Rectangle((0, 0), 1, 1, fc=c, ec='none', label=lab) for _, c, lab in parts]
    fig.legend(handles=handles, loc='upper left', bbox_to_anchor=(0.01, 0.995), ncol=3, handlelength=0.9,
               handleheight=0.9, handletextpad=0.35, columnspacing=0.8, fontsize=6.0)
    save(fig, 'fig10-failures')


if __name__ == '__main__':
    import sys
    figs = [fig_concept, fig_harness, fig_timeline, fig_frontier_method, fig_forest, fig_headroom, fig_roles,
            fig_mid_cost, fig_frontier2, fig_failures]
    for f in figs:
        if len(sys.argv) == 1 or any(a in f.__name__ for a in sys.argv[1:]):
            f()
