"""Paper figures from saved predictions / tables (no GPU) -> results/figures/*.pdf|png."""
import json, numpy as np, pandas as pd
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from sklearn.metrics import confusion_matrix, roc_curve, roc_auc_score, cohen_kappa_score
from config import RUNS, FIGS, TABLES, CACHE, REAL_STATS, METHOD_NAMES, BACKBONE_NAMES, parse_run
from data import load_split, read
from degrade import TYPES, TYPE_NAMES, apply, levels

# reference categorical palette in fixed order (never cycled)
C = dict(base='#2a78d6', rand='#eb6834', cal='#1baf7a', degracon='#4a3aa7', ord='#e87ba4', cal_kl='#eda100', cal_emd='#008300')
LAB = dict(base='Baseline', ord='+Ordinal', rand='Random corruption aug.', cal='Calibrated aug.',
           cal_kl='+Consistency (KL)', cal_emd='+Consistency (EMD)', degracon='DegraCon-DR (ours)')
INK, INK2, GRID = '#0b0b0b', '#52514e', '#e6e6e3'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 8, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': .5, 'axes.edgecolor': INK2,
                     'axes.labelcolor': INK, 'lines.linewidth': 2, 'savefig.dpi': 300, 'savefig.bbox': 'tight'})


def save(fig, name):
    fig.savefig(FIGS / f'{name}.pdf'); fig.savefig(FIGS / f'{name}.png'); plt.close(fig)


def fig3_calibration():
    d = pd.read_csv(REAL_STATS); tr = d[d.split == 'train']; z = np.load(CACHE / 'calib_fit.npz')
    t7 = pd.read_csv(TABLES / 'T7_calibration_fit.csv').set_index('Simulator')
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.4), gridspec_kw=dict(width_ratios=[1.2, 1]))
    lv = [1, 4, 6, 8, 10]
    ax[0].boxplot([tr[tr.clarity == v].sharp for v in lv], positions=range(5), widths=.5, showfliers=False,
                  medianprops=dict(color=INK))
    ax[0].set_xticks(range(5), lv); ax[0].set_xlabel('Human clarity score (training set)'); ax[0].set_ylabel('Band-pass sharpness')
    ax[0].set_title('(a) Sharpness follows human clarity', loc='left')
    bins = np.linspace(0, 1.8, 30)
    ax[1].hist(z['real'], bins, density=True, color='#b4b2a9', label='Real poor-quality')
    for k, c, ls in (('calibrated', C['degracon'], '-'), ('random', C['rand'], '--')):
        ax[1].hist(z[k], bins, density=True, histtype='step', color=c, ls=ls, lw=1.5,
                   label=f"{k.capitalize()} (KS={t7.loc[k, 'KS']:.2f})")
    ax[1].set_xlabel('Band-pass sharpness'); ax[1].set_ylabel('Density'); ax[1].legend(frameon=False, fontsize=6)
    ax[1].set_title('(b) Simulated vs real poor quality', loc='left')
    save(fig, 'fig3_calibration')


def fig4_levels():
    te = load_split('test'); lv = levels(); img = read(te[te.clarity == 10].path.iloc[0]); rng = np.random.default_rng(0)
    fig, ax = plt.subplots(len(TYPES), 6, figsize=(7.2, 6.2))
    heads = ['Clean', 'L1 (≈ clarity 8)', 'L2 (≈ 6)', 'L3 (≈ 4)', 'L4 (≈ 1)', 'L5 (beyond)']
    for i, t in enumerate(TYPES):
        ax[i, 0].imshow(img); ax[i, 0].set_ylabel(TYPE_NAMES[t], fontsize=7)
        for L in range(5): ax[i, L + 1].imshow(apply(img, t, lv[('cal', t)][L], rng))
    for j, h in enumerate(heads): ax[0, j].set_title(h, fontsize=7)
    for a in ax.flat: a.set_xticks([]); a.set_yticks([]); a.grid(False)
    save(fig, 'fig4_degradation_levels')


def _rob():
    f = TABLES / 'robust_all.csv'
    return pd.read_csv(f) if f.exists() else None


def fig5_robustness(rob, scheme):
    r = rob[rob.backbone == 'convnext_t']
    fig, ax = plt.subplots(1, 5, figsize=(7.2, 2.0), sharey=True)
    for i, t in enumerate(TYPES):
        for m in ('base', 'rand', 'cal', 'degracon'):
            x = r[(r.method == m) & ((r.scheme == 'clean') | ((r.scheme == scheme) & (r.type == t)))].sort_values('level')
            if len(x): ax[i].plot(x.level, x.qwk, color=C[m], marker='o', ms=3, lw=1.5, label=LAB[m])
        ax[i].set_title(TYPE_NAMES[t], fontsize=7); ax[i].set_xticks(range(6)); ax[i].set_xlabel('Severity level')
    ax[0].set_ylabel('QWK')
    h, l = ax[0].get_legend_handles_labels()
    fig.legend(h, l, loc='lower center', ncol=4, frameon=False, fontsize=6.5, bbox_to_anchor=(.5, -.2))
    save(fig, f'fig5_robustness_{scheme}')


def fig6_cd():
    """Average rank over the 50 corruption conditions; band = Nemenyi critical difference from the best."""
    f = TABLES / 'friedman.json'
    if not f.exists(): return
    j = json.load(open(f)); r = pd.Series(j['avg_rank']).sort_values(ascending=False); cd = j['CD']
    fig, ax = plt.subplots(figsize=(3.5, 2.1))
    best = r.min()
    ax.axvspan(best, best + cd, color='#e6e6e3', lw=0)
    ax.hlines(range(len(r)), len(r) + .5, r.values, color=GRID, lw=1)
    for i, (m, v) in enumerate(r.items()):
        ax.plot(v, i, 'o', color=C[m], ms=6, mec='white', mew=1.2, zorder=3)
        ax.text(v - .12, i, f'{v:.2f}', va='center', fontsize=6, color=INK)
    ax.set_yticks(range(len(r)), [LAB[m] for m in r.index], fontsize=6.5)
    ax.set_xlim(len(r) + .5, .5); ax.set_xlabel('Average rank (lower is better)'); ax.grid(False)
    ax.set_title(f"Friedman p = {j['friedman_p']:.1e} over {j['n_conditions']} conditions; "
                 f"shaded = within CD ({cd:.2f}) of best", fontsize=6.5, loc='left')
    save(fig, 'fig6_cd_diagram')


def fig7_gain(rob):
    r = rob[(rob.backbone == 'convnext_t') & (rob.scheme == 'cal')]
    a = r[r.method == 'degracon'].pivot(index='type', columns='level', values='qwk')
    b = r[r.method == 'base'].pivot(index='type', columns='level', values='qwk')
    if a.empty or b.empty: return
    d = (a - b).reindex(TYPES); v = max(np.abs(d.values).max(), 1e-3)
    fig, ax = plt.subplots(figsize=(4.4, 2.2))
    im = ax.imshow(d.values, cmap='PuOr_r', vmin=-v, vmax=v, aspect='auto')
    for (i, j), x in np.ndenumerate(d.values):
        ax.text(j, i, f'{x:+.2f}', ha='center', va='center', fontsize=6.5, color='white' if abs(x) > .6 * v else INK)
    ax.set_xticks(range(5), [f'L{i}' for i in range(1, 6)]); ax.set_yticks(range(5), [TYPE_NAMES[t] for t in TYPES]); ax.grid(False)
    fig.colorbar(im, ax=ax, shrink=.8, label='ΔQWK (ours − baseline)')
    save(fig, 'fig7_gain_heatmap')


def _preds(run):
    f = RUNS / run / 'preds.npz'
    return np.load(f) if f.exists() else None


def fig8_confusion_roc():
    runs = {m: _preds(f'convnext_t-{m}') for m in ('base', 'rand', 'degracon')}
    runs = {m: z for m, z in runs.items() if z is not None}
    if 'base' not in runs or 'degracon' not in runs: return
    fig, ax = plt.subplots(1, 3, figsize=(7.2, 2.3), gridspec_kw=dict(wspace=.45))
    for k, m in enumerate(('base', 'degracon')):
        cm = confusion_matrix(runs[m]['test_y'], runs[m]['test_p'].argmax(1), normalize='true')
        ax[k].imshow(cm, cmap='Blues', vmin=0, vmax=1); ax[k].grid(False)
        for (i, j), x in np.ndenumerate(cm):
            ax[k].text(j, i, f'{x:.2f}', ha='center', va='center', fontsize=6, color='white' if x > .5 else INK)
        ax[k].set_title(LAB[m], fontsize=8); ax[k].set_xlabel('Predicted grade'); ax[k].set_ylabel('True grade')
    for m, z in runs.items():
        y, s = z['test_y'] >= 2, z['test_p'][:, 2:].sum(1); f, t, _ = roc_curve(y, s)
        ax[2].plot(f, t, color=C[m], lw=1.5, label=f'{LAB[m]} ({roc_auc_score(y, s):.3f})')
    ax[2].plot([0, 1], [0, 1], color='#b4b2a9', lw=1, ls=':')
    ax[2].set_xlabel('1 − Specificity'); ax[2].set_ylabel('Sensitivity'); ax[2].set_title('Referable DR (grade ≥ 2)', fontsize=8)
    ax[2].legend(frameon=False, fontsize=5.5, loc='lower right', title='AUC', title_fontsize=6)
    save(fig, 'fig8_confusion_roc')


def fig9_real_clarity():
    te = load_split('test'); c = te.clarity.values
    bins = [('1–4', c <= 4), ('6', c == 6), ('8', c == 8), ('10', c == 10)]
    fig, ax = plt.subplots(figsize=(3.5, 2.2))
    for m in ('base', 'rand', 'cal', 'degracon'):
        z = _preds(f'convnext_t-{m}')
        if z is None: continue
        v = [cohen_kappa_score(z['test_y'][k], z['test_p'][k].argmax(1), weights='quadratic') for _, k in bins]
        ax.plot(range(4), v, color=C[m], marker='o', ms=3, lw=1.5, label=LAB[m])
    ax.set_xticks(range(4), [f'{b}\n(n={k.sum()})' for b, k in bins]); ax.set_xlabel('Real human clarity score (test set)')
    ax.set_ylabel('QWK'); ax.legend(frameon=False, fontsize=5.5)
    save(fig, 'fig9_real_clarity')


def main():
    FIGS.mkdir(parents=True, exist_ok=True)
    fig3_calibration(); fig4_levels()
    rob = _rob()
    if rob is not None:
        fig5_robustness(rob, 'cal'); fig5_robustness(rob, 'fixed'); fig7_gain(rob)
    fig6_cd(); fig8_confusion_roc(); fig9_real_clarity()
    print('figures written to', FIGS)


if __name__ == '__main__':
    main()
