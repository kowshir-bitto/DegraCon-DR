"""Fig. 1 methodology overview and Fig. 2 DegraCon-DR architecture (vector, no GPU)."""
import cv2, numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon
from config import FIGS, IMG
from data import load_split, read
from degrade import apply, levels

INK, INK2, LINE = '#0b0b0b', '#52514e', '#8a8984'
# tints of the reference categorical hues (fill / edge)
BLUE, VIOLET, GREEN, ORANGE, GREY = ('#e3eefb', '#2a78d6'), ('#e9e6f7', '#4a3aa7'), ('#e1f4ec', '#1baf7a'), \
    ('#fdebe2', '#eb6834'), ('#f1f0ec', '#8a8984')


def canvas(w, h, W, H):
    fig = plt.figure(figsize=(w, h)); ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis('off'); ax.set_aspect('equal')
    return fig, ax


def box(ax, x, y, w, h, col, title=None, body=None, fs=6.2, r=1.0, lw=.9, title_fs=None):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f'round,pad=0,rounding_size={r}', fc=col[0], ec=col[1], lw=lw))
    if title and body:
        ax.text(x + w / 2, y + h - 1.6, title, ha='center', va='top', fontsize=title_fs or fs + .6, weight='bold', color=INK)
        ax.text(x + w / 2, y + h - 4.6, body, ha='center', va='top', fontsize=fs, color=INK, linespacing=1.35)
    elif title:
        ax.text(x + w / 2, y + h / 2, title, ha='center', va='center', fontsize=fs, color=INK, linespacing=1.3)


def arrow(ax, p0, p1, txt=None, col=LINE, ls='-', off=(0, 1.1), fs=5.4, rad=0):
    ax.annotate('', p1, p0, arrowprops=dict(arrowstyle='-|>', color=col, lw=.9, ls=ls, mutation_scale=7,
                                            connectionstyle=f'arc3,rad={rad}', shrinkA=0, shrinkB=0))
    if txt:
        ax.text((p0[0] + p1[0]) / 2 + off[0], (p0[1] + p1[1]) / 2 + off[1], txt, ha='center', va='bottom',
                fontsize=fs, color=INK2, style='italic')


def thumb(ax, img, x, y, s):
    ax.imshow(cv2.resize(img, (160, 160)), extent=(x, x + s, y, y + s), zorder=3)


def sample_images():
    te = load_split('train')
    img = read(te[(te.clarity == 10) & (te.artifact == 0)].path.iloc[5])
    lv = levels(); rng = np.random.default_rng(3)
    return img, apply(img, 'haze', lv[('cal', 'haze')][2], rng), apply(img, 'illum', lv[('cal', 'illum')][2], rng)


# ---------------------------------------------------------------------------- Fig. 1
def lane(ax, pts, txt=None, col=LINE):
    """Orthogonal connector through the given points, arrow head on the last segment."""
    xs, ys = zip(*pts)
    ax.plot(xs[:-1], ys[:-1], color=col, lw=.9, solid_capstyle='butt')
    arrow(ax, pts[-2], pts[-1], col=col)
    if txt: ax.text((pts[1][0] + pts[2][0]) / 2, pts[1][1] + .5, txt, ha='center', va='bottom', fontsize=5.4, color=INK2, style='italic')


def fig1_methodology():
    img, deg, _ = sample_images()
    fig, ax = canvas(7.16, 3.05, 143, 61)
    cols = [(1, 'Data', BLUE), (30, 'Quality calibration', ORANGE), (59, 'Training', VIOLET),
            (88, 'Evaluation', GREEN), (117, 'Analysis', GREY)]
    for i, (x, name, c) in enumerate(cols):
        ax.text(x + 12.5, 59.2, f'{i + 1}. {name}', ha='center', va='center', fontsize=7.2, weight='bold', color=c[1])
    # 1 data (flows upward into the top lane)
    box(ax, 1, 1, 25, 24, BLUE, 'DeepDRiD', '2,000 fundus images\n500 patients\nsplit 1200 / 400 / 400\nDR grade 0–4 + quality\n(clarity, artefact)', fs=5.8)
    thumb(ax, img, 7.5, 28, 10.5)
    box(ax, 1, 41.5, 25, 9, BLUE, 'Fundus crop · pad · 512 px\nflip / rotate / scale', fs=5.6)
    arrow(ax, (13.5, 25), (13.5, 28)); arrow(ax, (13.5, 38.5), (13.5, 41.5))
    # 2 calibration (flows upward)
    box(ax, 30, 1, 25, 14, ORANGE, 'Image statistic', 'band-pass sharpness\nρ = 0.69 with clarity', fs=5.6)
    box(ax, 30, 18.5, 25, 14, ORANGE, 'Severity curves', 'blur · haze · illumination\nartefacts · low light', fs=5.6)
    box(ax, 30, 36, 25, 14.5, ORANGE, 'Calibrated sampler', 'clarity ℓ ~ p(ℓ) → sharpness\n→ severity s*\nKS p = 0.11 vs real poor', fs=5.4)
    arrow(ax, (42.5, 15), (42.5, 18.5)); arrow(ax, (42.5, 32.5), (42.5, 36))
    arrow(ax, (26, 8), (30, 8)); ax.text(28, 9, 'labels', ha='center', va='bottom', fontsize=5, color=INK2, style='italic')
    # top lane: preprocessed image -> clean view
    lane(ax, [(13.5, 50.5), (13.5, 54.5), (79.5, 54.5), (79.5, 49.2)], 'preprocessed image x')
    # 3 training: degraded view on the left (next to the sampler), clean view on the right
    thumb(ax, deg, 60, 40, 9); thumb(ax, img, 75, 40, 9)
    arrow(ax, (74.6, 44.5), (69.4, 44.5)); ax.text(72, 45.3, 'T(x; s*)', ha='center', va='bottom', fontsize=5, color=INK2, style='italic')
    ax.text(64.5, 39.3, 'x̃', ha='center', va='top', fontsize=6.4, style='italic')
    ax.text(79.5, 39.3, 'x', ha='center', va='top', fontsize=6.4, style='italic')
    arrow(ax, (55, 44.5), (59.6, 44.5)); ax.text(57.3, 45.2, 's*', ha='center', va='bottom', fontsize=5, color=INK2, style='italic')
    box(ax, 59, 18.5, 25, 14, VIOLET, 'DegraCon-DR', 'shared ConvNeXt-T on x, x̃\nexact-CAM head', fs=5.6)
    box(ax, 59, 1, 25, 14, VIOLET, 'Objective', 'L_ord + λ₁ L_cons + λ₂ L_cam\n20 epochs · AdamW', fs=5.4)
    arrow(ax, (71.5, 36.5), (71.5, 32.5)); arrow(ax, (71.5, 18.5), (71.5, 15))
    # 4 evaluation
    box(ax, 88, 36, 25, 14.5, GREEN, 'Clean test (n = 400)', 'QWK · Acc · F1 · AUC\nreferable-DR sens / spec\n6 backbones + ablation', fs=5.4)
    box(ax, 88, 18.5, 25, 14, GREEN, 'Corruption benchmark', '5 types × 5 levels × 2 schemes\nQWK drop · flip rate', fs=5.4)
    box(ax, 88, 1, 25, 14, GREEN, 'Real image quality', 'good (n = 180) vs poor (220)\nQWK by human clarity', fs=5.4)
    for y in (43, 25.5, 8): arrow(ax, (84, 25.5), (88, y))
    # 5 analysis
    box(ax, 117, 26, 25, 24.5, GREY, 'Statistics', 'bootstrap 95% CI\npaired bootstrap ΔQWK\nMcNemar · DeLong\nWilcoxon · Friedman +\nNemenyi CD', fs=5.4)
    box(ax, 117, 1, 25, 22, GREY, 'Explainability', 'Grad-CAM++ clean vs degraded\nCAM stability (cosine, IoU)\ndeletion / insertion AUC\nt-SNE invariance', fs=5.4)
    arrow(ax, (113, 43), (117, 40)); arrow(ax, (113, 25.5), (117, 32)); arrow(ax, (113, 8), (117, 12))
    fig.savefig(FIGS / 'fig1_methodology.pdf', bbox_inches='tight'); fig.savefig(FIGS / 'fig1_methodology.png', dpi=300, bbox_inches='tight')
    plt.close(fig)


# ---------------------------------------------------------------------------- Fig. 2
def block3d(ax, x, y, w, h, d, col, label=None, sub=None):
    """Feature-map slab: front face w×h plus depth d (drawn as an oblique offset)."""
    fc, ec = col
    ax.add_patch(Polygon([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], fc=fc, ec=ec, lw=.7, zorder=2))
    ax.add_patch(Polygon([(x, y + h), (x + d, y + h + d * .6), (x + w + d, y + h + d * .6), (x + w, y + h)], fc=ec, alpha=.25, ec=ec, lw=.7, zorder=2))
    ax.add_patch(Polygon([(x + w, y), (x + w + d, y + d * .6), (x + w + d, y + h + d * .6), (x + w, y + h)], fc=ec, alpha=.4, ec=ec, lw=.7, zorder=2))
    if label: ax.text(x + w / 2 + d / 2, y - 1.2, label, ha='center', va='top', fontsize=5.4, color=INK, weight='bold')
    if sub: ax.text(x + w / 2 + d / 2, y - 3.5, sub, ha='center', va='top', fontsize=4.8, color=INK2, linespacing=1.25)


def backbone(ax, y0, top):
    """ConvNeXt-T at 384 px: stem /4, stages (blocks, channels, size) = (3,96,96)(3,192,48)(9,384,24)(3,768,12)."""
    specs = [('Stem', '4×4 conv\nstride 4', 1.6, 15, 3), ('Stage 1', '3 blocks\n96 × 96²', 2.0, 15, 3.2),
             ('Stage 2', '3 blocks\n192 × 48²', 3.0, 11, 3.6), ('Stage 3', '9 blocks\n384 × 24²', 4.6, 8, 4.0),
             ('Stage 4', '3 blocks\n768 × 12²', 6.4, 5.5, 4.4)]
    x = 23; ends = []
    for name, sub, w, h, d in specs:
        block3d(ax, x, y0 + (15 - h) / 2, w, h, d, VIOLET, name, sub if top else None)
        ends.append((x, x + w + d)); x += w + d + 4.6
    for (_, a1), (b0, _) in zip(ends[:-1], ends[1:]):
        arrow(ax, (a1 + .3, y0 + 7.5), (b0 - .3, y0 + 7.5))
    return ends[-1][1]


def fig2_architecture():
    img, deg, _ = sample_images()
    fig, ax = canvas(7.16, 3.35, 143, 67)
    yt, yb = 44, 11          # top (clean) / bottom (degraded) stream baselines
    thumb(ax, img, 1, yt, 15); thumb(ax, deg, 1, yb, 15)
    ax.text(8.5, yt + 16.2, r'Clean $x$', ha='center', fontsize=6.6, weight='bold')
    ax.text(8.5, yb - 1.3, r'Degraded $\tilde{x}$', ha='center', va='top', fontsize=6.6, weight='bold')
    box(ax, 1.5, 30.5, 14, 9.5, ORANGE, 'calibrated\ndegradation\n' + r'$T(\cdot\,;s^*)$', fs=5.2, r=.8)
    arrow(ax, (8.5, yt), (8.5, 40)); arrow(ax, (8.5, 30.5), (8.5, yb + 15))
    xe = backbone(ax, yt, True); backbone(ax, yb, False)
    arrow(ax, (16.4, yt + 7.5), (22.7, yt + 7.5)); arrow(ax, (16.4, yb + 7.5), (22.7, yb + 7.5))
    ax.annotate('', (50, yb + 17), (50, yt - 8), arrowprops=dict(arrowstyle='<->', color=VIOLET[1], lw=.8, ls=(0, (3, 2))))
    ax.text(51.3, (yb + 17 + yt - 8) / 2, 'shared weights', fontsize=5.6, color=VIOLET[1], va='center', style='italic')
    ax.text(48, 64.5, 'ConvNeXt-T backbone (ImageNet-22k pretrained)', ha='center', fontsize=6.2, color=VIOLET[1], weight='bold')
    # head: per-pixel LayerNorm -> F; GAP+FC -> p ; exact CAM -> M
    hx = xe + 3.5; out = {}
    for y, t in ((yt, ''), (yb, r'\tilde')):
        box(ax, hx, y + 3.5, 9, 8, VIOLET, 'LayerNorm\n(per pixel)', fs=4.9, r=.6)
        arrow(ax, (xe + .3, y + 7.5), (hx, y + 7.5))
        box(ax, hx + 12.5, y + 8.5, 10, 6.2, GREEN, 'GAP → FC\n→ softmax', fs=4.9, r=.6)
        box(ax, hx + 12.5, y + .3, 10, 6.2, GREEN, r'CAM $\mathbf{w}_c^{\top}F$', fs=5.2, r=.6)
        arrow(ax, (hx + 9, y + 8.8), (hx + 12.5, y + 11.6)); arrow(ax, (hx + 9, y + 6.2), (hx + 12.5, y + 3.4))
        ax.text(hx + 10.6, y + 7.5, rf'${t}{{F}}$', fontsize=5.8, ha='center', va='center')
        ax.text(hx + 23.6, y + 11.6, rf'${t}{{p}}$', fontsize=7, va='center')
        ax.text(hx + 23.6, y + 3.4, rf'${t}{{M}}$', fontsize=7, va='center')
        out[t] = (y + 11.6, y + 3.4)
    # losses (prob. paths solid green, explanation paths dashed violet)
    lx = hx + 29.5; W = 142 - lx; sx = hx + 26.5
    box(ax, lx, 50, W, 12, ORANGE, 'Ordinal consistency', r'$\mathcal{L}_{cons}=\mathrm{EMD}^2(\mathrm{sg}[p],\,\tilde{p})$' + '\n0↔4 error costs more than 0↔1', fs=5.1, title_fs=5.9)
    box(ax, lx, 34, W, 12, ORANGE, 'CAM stability', r'$\mathcal{L}_{cam}=1-\cos(\mathrm{sg}[M],\,\tilde{M})$' + '\nexplanation must not move', fs=5.1, title_fs=5.9)
    box(ax, lx, 18, W, 12, ORANGE, 'Ordinal supervision', r'$\mathcal{L}_{ord}=\mathrm{CE}+\mathrm{EMD}^2(\cdot,y)$' + '\non both ' + r'$p$ and $\tilde{p}$', fs=5.1, title_fs=5.9)
    box(ax, lx, 1, W, 14, GREY, 'Total objective', r'$\mathcal{L}=\mathcal{L}_{ord}(p)+\mathcal{L}_{ord}(\tilde{p})$' + '\n' + r'$+\lambda_1\mathcal{L}_{cons}+\lambda_2\mathcal{L}_{cam}$' + '\n' + r'$\lambda_1=1,\ \lambda_2=0.5$; inference: clean branch', fs=5.0, title_fs=5.9)
    arrow(ax, (sx, out[''][0]), (lx, 57), col=GREEN[1]); arrow(ax, (sx, out[r'\tilde'][0]), (lx, 53), col=GREEN[1])
    arrow(ax, (sx, out[''][1]), (lx, 41), col=VIOLET[1], ls=(0, (3, 2))); arrow(ax, (sx, out[r'\tilde'][1]), (lx, 37), col=VIOLET[1], ls=(0, (3, 2)))
    arrow(ax, (lx + W / 2, 18), (lx + W / 2, 15))
    ax.text(lx + W / 2, -1.2, r'sg[$\cdot$] = stop-gradient (clean view is the anchor)', ha='center', va='top', fontsize=4.9, color=INK2, style='italic')
    fig.savefig(FIGS / 'fig2_architecture.pdf', bbox_inches='tight'); fig.savefig(FIGS / 'fig2_architecture.png', dpi=300, bbox_inches='tight')
    plt.close(fig)


if __name__ == '__main__':
    FIGS.mkdir(parents=True, exist_ok=True)
    fig1_methodology(); fig2_architecture(); print('diagrams written to', FIGS)
