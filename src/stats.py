"""All paper tables and statistical tests -> results/tables/*.csv (+ .tex for the main ones).

T1 dataset | T2 backbone comparison | T3 ablation | T4 robustness | T4b per-type robustness
T5 real image-quality strata | T6 significance tests | T7 calibration fit | friedman.json (CD diagram)
(T8/T9 XAI tables are written by xai.py)
"""
import json, numpy as np, pandas as pd
from scipy import stats
from sklearn.metrics import cohen_kappa_score, f1_score, roc_auc_score, confusion_matrix
from statsmodels.stats.contingency_tables import mcnemar
from config import RUNS, TABLES, REAL_STATS, CACHE, BACKBONE_NAMES, METHOD_NAMES, parse_run
from data import load_all, load_split, read
from degrade import Degrader, sharpness

TEST = load_split('test')
OURS = 'convnext_t-degracon'


def qwk(y, p):
    return cohen_kappa_score(y, p, weights='quadratic')


def label(run):
    b, m = parse_run(run)
    return f'{BACKBONE_NAMES[b]} | {METHOD_NAMES[m]}'


def to_tex(df, name, caption):
    cols = list(df.columns)
    lines = [r'\begin{table}[t]', r'\centering', rf'\caption{{{caption}}}', r'\label{tab:' + name + '}',
             r'\resizebox{\columnwidth}{!}{%', r'\begin{tabular}{' + 'l' * (len(cols) > 0) + 'c' * (len(cols) - 1) + '}',
             r'\toprule', ' & '.join(cols) + r' \\', r'\midrule']
    for _, r in df.iterrows():
        lines.append(' & '.join(f'{v:.4f}' if isinstance(v, float) else str(v) for v in r.values) + r' \\')
    lines += [r'\bottomrule', r'\end{tabular}}', r'\end{table}']
    (TABLES / f'{name}.tex').write_text('\n'.join(lines).replace('_', r'\_').replace('±', r'$\pm$').replace('≥', r'$\geq$'))


# ------------------------------------------------------------------ helpers
def delong(y, s1, s2):
    """DeLong test for two correlated ROC AUCs (fast version, Sun & Xu 2014). Returns p-value."""
    def midrank(x):
        j = np.argsort(x); z = x[j]; n = len(x); t = np.zeros(n); i = 0
        while i < n:
            k = i
            while k < n and z[k] == z[i]: k += 1
            t[i:k] = 0.5 * (i + k - 1) + 1; i = k
        o = np.empty(n); o[j] = t; return o
    y = np.asarray(y).astype(bool)
    pos, neg = np.vstack([s1[y], s2[y]]), np.vstack([s1[~y], s2[~y]])
    m, n = pos.shape[1], neg.shape[1]
    tx = np.array([midrank(r) for r in pos]); ty = np.array([midrank(r) for r in neg])
    tz = np.array([midrank(np.r_[a, b]) for a, b in zip(pos, neg)])
    auc = tz[:, :m].sum(1) / (m * n) - (m + 1) / (2 * n)
    v10 = (tz[:, :m] - tx) / n; v01 = 1 - (tz[:, m:] - ty) / m
    S = np.cov(v10) / m + np.cov(v01) / n
    return 2 * stats.norm.sf(abs((auc[0] - auc[1]) / np.sqrt(S[0, 0] + S[1, 1] - 2 * S[0, 1])))


def boot_ci(y, P, n=1000):
    rng = np.random.default_rng(0)
    v = [qwk(y[i], P[i].argmax(1)) for i in (rng.integers(0, len(y), len(y)) for _ in range(n))]
    lo, hi = np.percentile(v, [2.5, 97.5])
    return f'[{lo:.3f}, {hi:.3f}]'


def all_metrics(y, P):
    pred = P.argmax(1); ref, pref = y >= 2, pred >= 2
    tn, fp, fn, tp = confusion_matrix(ref, pref).ravel()
    return dict(QWK=qwk(y, pred), QWK_95CI=boot_ci(y, P), Acc=(pred == y).mean(), F1=f1_score(y, pred, average='macro'),
                AUC=roc_auc_score(y, P, multi_class='ovr', average='macro'), AUC_ref=roc_auc_score(ref, P[:, 2:].sum(1)),
                Sens_ref=tp / (tp + fn), Spec_ref=tn / (tn + fp))


def load_runs():
    R = {}
    for f in sorted(RUNS.glob('*/preds.npz')):
        z = np.load(f)
        R[f.parent.name] = dict(P=z['test_p'], y=z['test_y'], **json.load(open(f.parent / 'result.json'))['result'])
    return R


# ------------------------------------------------------------------ tables
def t1():
    d = load_all()
    t = pd.crosstab(d.split, d.dr).reindex(['train', 'val', 'test'])
    t.columns = [f'Grade {c}' for c in t.columns]
    t['Poor quality (%)'] = d.groupby('split').quality.apply(lambda q: round(100 * (q == 0).mean(), 1))
    t['Patients'] = d.groupby('split').patient_id.nunique(); t['Images'] = d.groupby('split').size()
    t = t.reset_index().rename(columns={'split': 'Split'})
    t.to_csv(TABLES / 'T1_dataset.csv', index=False); to_tex(t, 'T1_dataset', 'DeepDRiD regular-fundus dataset.')


def t2_t3(R):
    rows = [dict(run=k, backbone=parse_run(k)[0], method=parse_run(k)[1], **all_metrics(r['y'], r['P']),
                 Params_M=r['params_M'], GFLOPs=r['gflops'], ms_img=r['ms_per_img']) for k, r in R.items()]
    df = pd.DataFrame(rows); df.to_csv(TABLES / 'all_runs.csv', index=False)
    show = ['QWK', 'QWK_95CI', 'Acc', 'F1', 'AUC', 'AUC_ref', 'Sens_ref', 'Spec_ref']
    t2 = df[(df.method == 'base') | (df.method == 'degracon')].copy()
    t2['Model'] = [f'{BACKBONE_NAMES[b]}' + (' + DegraCon-DR' if m == 'degracon' else '') for b, m in zip(t2.backbone, t2.method)]
    t2 = t2[['Model'] + show + ['Params_M', 'GFLOPs', 'ms_img']].sort_values('QWK')
    t2.to_csv(TABLES / 'T2_backbones.csv', index=False)
    to_tex(t2.drop(columns=['ms_img']), 'T2_backbones', 'Comparison with backbone baselines on the DeepDRiD test set.')
    t3 = df[df.backbone == 'convnext_t'].copy()
    t3['Method'] = t3.method.map(METHOD_NAMES)
    t3 = t3.set_index('method').reindex([m for m in METHOD_NAMES if m in set(t3.method)]).reset_index()
    t3 = t3[['Method'] + show]
    t3.to_csv(TABLES / 'T3_ablation.csv', index=False)
    to_tex(t3, 'T3_ablation', 'Ablation study (ConvNeXt-T backbone), clean test set.')


def load_robust():
    fs = sorted(RUNS.glob('*/robust.csv'))
    if not fs: return None
    r = pd.concat([pd.read_csv(f) for f in fs])
    r['backbone'] = r.run.map(lambda x: parse_run(x)[0]); r['method'] = r.run.map(lambda x: parse_run(x)[1])
    r.to_csv(TABLES / 'robust_all.csv', index=False)
    return r


def t4(rob):
    clean = rob[rob.scheme == 'clean'].set_index('run').qwk
    g = rob[rob.scheme != 'clean'].groupby(['run', 'scheme'])[['qwk', 'auc_ref', 'cam_cos', 'cam_iou', 'flip']].mean().reset_index()
    g['drop'] = g.run.map(clean) - g.qwk
    t = g.pivot(index='run', columns='scheme', values=['qwk', 'drop', 'auc_ref', 'cam_cos', 'cam_iou', 'flip'])
    t.columns = [f'{a}_{b}' for a, b in t.columns]
    t.insert(0, 'clean_qwk', clean)
    t.insert(0, 'Model', [label(x) for x in t.index])
    t = t.sort_values('qwk_cal')
    t.reset_index(drop=True).to_csv(TABLES / 'T4_robustness.csv', index=False)
    to_tex(t[['Model', 'clean_qwk', 'qwk_cal', 'drop_cal', 'qwk_fixed', 'drop_fixed', 'cam_cos_cal', 'flip_cal']].round(4),
           'T4_robustness', 'Robustness on the corruption benchmark (mean over 5 types × 5 levels).')
    pt = rob[(rob.backbone == 'convnext_t') & (rob.scheme == 'cal')].groupby(['method', 'type']).qwk.mean().unstack()
    pt.index = pt.index.map(METHOD_NAMES); pt.round(4).to_csv(TABLES / 'T4b_robustness_per_type.csv')


def t5(R):
    q = TEST.quality.values; rows = []
    for k, r in R.items():
        row = dict(Model=label(k))
        for lab, mask in (('good', q == 1), ('poor', q == 0)):
            row[f'QWK_{lab}'] = qwk(r['y'][mask], r['P'][mask].argmax(1))
            row[f'CI_{lab}'] = boot_ci(r['y'][mask], r['P'][mask])
        row['gap'] = row['QWK_good'] - row['QWK_poor']; rows.append(row)
    t = pd.DataFrame(rows).sort_values('QWK_poor')
    t.to_csv(TABLES / 'T5_real_quality.csv', index=False)
    to_tex(t, 'T5_real_quality', f'QWK on real good-quality (n={(q == 1).sum()}) and poor-quality (n={(q == 0).sum()}) test images.')


def t6(R, rob):
    if OURS not in R: return
    a = R[OURS]; y = a['y']; rows = []
    for k, b in R.items():
        if k == OURS: continue
        ca, cb = a['P'].argmax(1) == y, b['P'].argmax(1) == y
        p_mc = mcnemar([[(ca & cb).sum(), (ca & ~cb).sum()], [(~ca & cb).sum(), (~ca & ~cb).sum()]], exact=True).pvalue
        rng = np.random.default_rng(0); diffs = []
        for _ in range(2000):
            i = rng.integers(0, len(y), len(y))
            diffs.append(qwk(y[i], a['P'][i].argmax(1)) - qwk(y[i], b['P'][i].argmax(1)))
        diffs = np.array(diffs)
        row = dict(Comparison=f'DegraCon-DR vs {label(k)}', dQWK=qwk(y, a['P'].argmax(1)) - qwk(y, b['P'].argmax(1)),
                   dQWK_95CI=f'[{np.percentile(diffs, 2.5):.3f}, {np.percentile(diffs, 97.5):.3f}]',
                   p_bootstrap=min(1., 2 * min((diffs <= 0).mean(), (diffs >= 0).mean())),
                   p_McNemar=p_mc, p_DeLong_ref=delong(y >= 2, a['P'][:, 2:].sum(1), b['P'][:, 2:].sum(1)))
        if rob is not None:  # paired over the 50 corruption conditions
            A = rob[(rob.run == OURS) & (rob.scheme != 'clean')].sort_values(['scheme', 'type', 'level']).qwk.values
            B = rob[(rob.run == k) & (rob.scheme != 'clean')].sort_values(['scheme', 'type', 'level']).qwk.values
            if len(A) and len(A) == len(B):
                row['dQWK_corrupt'] = (A - B).mean(); row['p_Wilcoxon_corrupt'] = stats.wilcoxon(A, B).pvalue
        rows.append(row)
    t = pd.DataFrame(rows)
    t.to_csv(TABLES / 'T6_significance.csv', index=False)
    to_tex(t.round(4), 'T6_significance', 'Statistical significance of DegraCon-DR against every other model.')
    if rob is None: return
    piv = rob[(rob.backbone == 'convnext_t') & (rob.scheme != 'clean')].pivot_table(
        index=['scheme', 'type', 'level'], columns='method', values='qwk').dropna(axis=1)
    if piv.shape[1] >= 3:
        k, n = piv.shape[1], piv.shape[0]
        fr = stats.friedmanchisquare(*[piv[c] for c in piv.columns])
        q_a = {3: 2.343, 4: 2.569, 5: 2.728, 6: 2.850, 7: 2.949}[k]  # Nemenyi, alpha = 0.05
        json.dump(dict(friedman_chi2=fr.statistic, friedman_p=fr.pvalue, n_conditions=n,
                       avg_rank=piv.rank(axis=1, ascending=False).mean().to_dict(), CD=q_a * np.sqrt(k * (k + 1) / (6 * n))),
                  open(TABLES / 'friedman.json', 'w'), indent=1)


def t7():
    """Does the calibrated simulator reproduce real poor-quality sharpness? (KS + Wasserstein)"""
    d = pd.read_csv(REAL_STATS); tr = d[d.split == 'train']
    good = tr[(tr.clarity == 10) & (tr.artifact == 0)].sample(100, random_state=1)
    deg, rng = Degrader(), np.random.default_rng(0); sim = {'calibrated': [], 'random': []}
    from degrade import TYPES
    for i, p in enumerate(good.path):
        img, t = read(p), TYPES[i % len(TYPES)]
        sim['calibrated'].append(sharpness(deg.sample(img, rng, calibrated=True, t=t)))
        sim['random'].append(sharpness(deg.sample(img, rng, calibrated=False, t=t)))
    real = tr[tr.quality == 0].sharp.values
    np.savez(CACHE / 'calib_fit.npz', real=real, **{k: np.array(v) for k, v in sim.items()})
    rows = []
    for k, v in sim.items():
        ks = stats.ks_2samp(real, v)
        rows.append(dict(Simulator=k, KS=ks.statistic, KS_p=ks.pvalue, Wasserstein=stats.wasserstein_distance(real, v)))
    t = pd.DataFrame(rows); t.to_csv(TABLES / 'T7_calibration_fit.csv', index=False)
    to_tex(t, 'T7_calibration_fit', 'Distance between simulated and real poor-quality sharpness distributions.')


def main():
    TABLES.mkdir(parents=True, exist_ok=True)
    t1(); t7()
    R = load_runs()
    if not R: return
    rob = load_robust()
    t2_t3(R); t5(R)
    if rob is not None: t4(rob)
    t6(R, rob)
    print('tables written to', TABLES)


if __name__ == '__main__':
    main()
