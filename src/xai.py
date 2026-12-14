"""XAI: baseline vs DegraCon-DR (ConvNeXt-T). Needs GPU.

fig10 Grad-CAM++ grid, clean and degraded, one image per grade
fig11 deletion / insertion faithfulness curves
fig12 t-SNE of clean vs degraded features
T8    deletion / insertion AUC (+ Wilcoxon), agreement of exact CAM with Grad-CAM++
T9    clean-vs-degraded feature cosine similarity
"""
import numpy as np, pandas as pd, torch, torch.nn.functional as F, cv2
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.stats import spearmanr, wilcoxon
from sklearn.manifold import TSNE
from pytorch_grad_cam import GradCAMPlusPlus
from pytorch_grad_cam.utils.model_targets import ClassifierOutputTarget
from config import RUNS, TABLES, INPUT
from data import load_split, read, to_tensor
from degrade import levels, TYPE_NAMES
from robustness import load_model, degraded_image
from figures import save, C, LAB, INK

GRID_DEG = ('haze', 2)   # (type, level index) for the qualitative grid: L3 ~ clarity 4
TSNE_DEG = ('blur', 3)


def gradcampp(net, x, cls):
    cam = GradCAMPlusPlus(model=net, target_layers=[net.body.stages[-1]])
    return cam(input_tensor=x, targets=[ClassifierOutputTarget(int(c)) for c in cls])


def overlay(img, cam):
    img = cv2.resize(img, (INPUT, INPUT)); h = cv2.resize(cam, (INPUT, INPUT))
    h = (h - h.min()) / (h.max() - h.min() + 1e-8)
    return (0.55 * img + 0.45 * cv2.applyColorMap((h * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)[..., ::-1]).astype(np.uint8)


def fig10_grid(nets, te):
    t, L = GRID_DEG; s = levels()[('cal', t)][L]
    pred = np.load(RUNS / 'convnext_t-degracon' / 'preds.npz')['test_p'].argmax(1)
    picks = []
    for g in range(5):
        ok = np.where((te.dr.values == g) & (pred == g) & (te.quality.values == 1))[0]
        picks.append(ok[0] if len(ok) else np.where(te.dr.values == g)[0][0])
    fig, ax = plt.subplots(5, 6, figsize=(7.2, 6.4))
    heads = ['Clean', 'Baseline', 'DegraCon-DR', f'{TYPE_NAMES[t]} (L{L + 1})', 'Baseline', 'DegraCon-DR']
    for i, k in enumerate(picks):
        r = te.iloc[k]
        for j, im in enumerate((read(r.path), degraded_image(r, t, s))):
            x = to_tensor(im)[None].cuda()
            ax[i, 3 * j].imshow(cv2.resize(im, (INPUT, INPUT)))
            for q, m in enumerate(('base', 'degracon')):
                ax[i, 3 * j + 1 + q].imshow(overlay(im, gradcampp(nets[m], x, [r.dr])[0]))
        ax[i, 0].set_ylabel(f'Grade {r.dr}', fontsize=7)
    for j, h in enumerate(heads): ax[0, j].set_title(h, fontsize=7)
    for a in ax.flat: a.set_xticks([]); a.set_yticks([]); a.grid(False)
    save(fig, 'fig10_gradcam_grid')


@torch.no_grad()
def _prob(net, xs, c):
    with torch.autocast('cuda', torch.bfloat16):
        return net(xs).float().softmax(1)[:, c].cpu().numpy()


def deletion_insertion(net, te, n=100, steps=16):
    """Remove (deletion) / reveal (insertion) pixels in Grad-CAM++ order; area under class-probability curve."""
    idx = np.random.default_rng(0).choice(len(te), n, replace=False)
    fr = np.linspace(0, 1, steps + 1); D, I, agree = [], [], []
    for k in idx:
        x = to_tensor(read(te.iloc[k].path))[None].cuda()
        with torch.no_grad():
            lg, f = net(x, return_fmap=True); c = int(lg.argmax(1))
            exact = F.relu(net.cam(f.float(), torch.tensor([c], device='cuda')))[0].cpu().numpy()
        cam = gradcampp(net, x, [c])[0]
        agree.append(spearmanr(cv2.resize(exact, cam.shape[::-1]).ravel(), cam.ravel())[0])
        order = np.argsort(-cam.ravel()); ref = F.avg_pool2d(x, 31, 1, 15); xd, xi = [], []
        for a in fr:
            m = np.zeros(cam.size, np.float32); m[order[:int(a * cam.size)]] = 1
            m = torch.from_numpy(m.reshape(cam.shape)).cuda()[None, None]
            xd.append(x * (1 - m) + ref * m); xi.append(ref * (1 - m) + x * m)
        D.append(_prob(net, torch.cat(xd), c)); I.append(_prob(net, torch.cat(xi), c))
    D, I = np.array(D), np.array(I)
    return fr, D, I, np.trapezoid(D, fr, axis=1), np.trapezoid(I, fr, axis=1), float(np.nanmean(agree))


@torch.no_grad()
def features(net, te, deg=None):
    out = []
    for i in range(0, len(te), 40):
        ims = [degraded_image(r, *deg) if deg else read(r.path) for r in te.iloc[i:i + 40].itertuples()]
        with torch.autocast('cuda', torch.bfloat16):
            _, f = net(torch.stack([to_tensor(im) for im in ims]).cuda(), return_fmap=True)
        out.append(f.float().mean((2, 3)).cpu())
    return torch.cat(out).numpy()


def main():
    te = load_split('test')
    nets = {m: load_model(RUNS / f'convnext_t-{m}') for m in ('base', 'degracon')}
    fig10_grid(nets, te)

    fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.2)); rows, raw = [], {}
    for m, net in nets.items():
        fr, D, I, dauc, iauc, ag = deletion_insertion(net, te)
        ax[0].plot(fr, D.mean(0), color=C[m], lw=1.5, label=LAB[m]); ax[1].plot(fr, I.mean(0), color=C[m], lw=1.5, label=LAB[m])
        raw[m] = (dauc, iauc)
        rows.append(dict(Model=LAB[m], Deletion_AUC=dauc.mean(), Insertion_AUC=iauc.mean(), CAM_vs_GradCAMpp_rho=ag))
    rows[1]['p_deletion'] = wilcoxon(raw['base'][0], raw['degracon'][0]).pvalue
    rows[1]['p_insertion'] = wilcoxon(raw['base'][1], raw['degracon'][1]).pvalue
    pd.DataFrame(rows).to_csv(TABLES / 'T8_xai_faithfulness.csv', index=False)
    ax[0].set_title('(a) Deletion (lower = more faithful)', fontsize=8, loc='left')
    ax[1].set_title('(b) Insertion (higher = more faithful)', fontsize=8, loc='left')
    for a in ax: a.set_xlabel('Fraction of pixels removed / revealed'); a.set_ylabel('Class probability'); a.legend(frameon=False, fontsize=6)
    save(fig, 'fig11_deletion_insertion')

    t, L = TSNE_DEG; deg = (t, levels()[('cal', t)][L])
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 3.0)); rows = []
    for k, (m, net) in enumerate(nets.items()):
        fc, fd = features(net, te), features(net, te, deg)
        z = TSNE(2, random_state=0, perplexity=30).fit_transform(np.r_[fc, fd]); n = len(fc)
        col = plt.cm.viridis(te.dr.values / 4)
        ax[k].scatter(z[:n, 0], z[:n, 1], c=col, s=6, marker='o', label='clean')
        ax[k].scatter(z[n:, 0], z[n:, 1], c=col, s=10, marker='x', lw=.6, label=f'{TYPE_NAMES[t]} L{L + 1}')
        ax[k].set_title(LAB[m], fontsize=8); ax[k].set_xticks([]); ax[k].set_yticks([])
        cos = (fc * fd).sum(1) / (np.linalg.norm(fc, axis=1) * np.linalg.norm(fd, axis=1))
        rows.append(dict(Model=LAB[m], degradation=f'{t} L{L + 1}', feature_cosine_mean=cos.mean(), feature_cosine_sd=cos.std()))
    ax[0].legend(frameon=False, fontsize=6)
    fig.colorbar(plt.cm.ScalarMappable(cmap='viridis', norm=plt.Normalize(0, 4)), ax=ax, label='DR grade', shrink=.8)
    save(fig, 'fig12_tsne'); pd.DataFrame(rows).to_csv(TABLES / 'T9_feature_invariance.csv', index=False)
    print('xai done')


if __name__ == '__main__':
    main()
