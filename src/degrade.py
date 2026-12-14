"""Fundus degradation simulator, sharpness statistic, and calibration to human quality labels.

Five photometric degradations (no geometry change, so clean/degraded CAMs stay aligned), each
with severity s in [0, 1]. With calibrated=True, s is chosen so the degraded image's band-pass
sharpness matches real DeepDRiD training images at a human clarity / artefact level drawn from
the label distribution.
"""
import json
from concurrent.futures import ProcessPoolExecutor
import cv2, numpy as np, pandas as pd
from config import CALIB, REAL_STATS

TYPES = ['blur', 'haze', 'illum', 'artifact', 'lowlight']
TYPE_NAMES = dict(blur='Defocus blur', haze='Cataract haze', illum='Uneven illumination',
                  artifact='Lashes / dust / glare', lowlight='Low light + noise')


# ---------------------------------------------------------------- image statistics
def fundus_mask(img):
    return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) > 15


def sharpness(img):
    """Vessel-scale band-pass sharpness: log variance of the Laplacian of a sigma=1 blurred green channel."""
    m = cv2.erode(fundus_mask(img).astype(np.uint8), np.ones((15, 15), np.uint8)).astype(bool)
    g = cv2.GaussianBlur(img[..., 1].astype(np.float32), (0, 0), 1.0)
    return float(np.log1p(cv2.Laplacian(g, cv2.CV_32F)[m].var()))


# ---------------------------------------------------------------- degradations
def _blur(img, s, rng):
    return cv2.GaussianBlur(img, (0, 0), 0.3 + 6.0 * s)


def _haze(img, s, rng):  # cataract-like veil: low-pass + bright veil + contrast loss
    x = cv2.GaussianBlur(img, (0, 0), 0.3 + 4 * s).astype(np.float32)
    a = 0.65 * s
    return np.clip(x * (1 - a) + np.array([220, 210, 190], np.float32) * a, 0, 255).astype(np.uint8)


def _illum(img, s, rng):  # uneven illumination: off-centre dark gradient + mild defocus
    h, w = img.shape[:2]
    cx, cy = rng.uniform(0, 1) * w, rng.uniform(0, 1) * h
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (0.9 * w)
    gain = 1 - 0.85 * s * np.clip(d, 0, 1) ** 1.5
    x = cv2.GaussianBlur(img, (0, 0), 0.3 + 2.0 * s).astype(np.float32)
    return np.clip(x * gain[..., None], 0, 255).astype(np.uint8)


def _artifact(img, s, rng):  # eyelash shadows, dust spots, specular reflections
    h, w = img.shape[:2]
    over = np.zeros((h, w), np.float32)
    for _ in range(int(1 + 6 * s)):
        p0 = (int(rng.uniform(0, w)), int(rng.uniform(0, h)))
        p1 = (int(p0[0] + rng.normal(0, w / 3)), int(p0[1] + rng.normal(0, h / 6)))
        cv2.line(over, p0, p1, 1.0, int(4 + 18 * s))
    for _ in range(int(2 + 12 * s)):
        cv2.circle(over, (int(rng.uniform(0, w)), int(rng.uniform(0, h))), int(rng.uniform(3, 6 + 20 * s)), 0.8, -1)
    over = cv2.GaussianBlur(over, (0, 0), 6 + 10 * s)
    x = cv2.GaussianBlur(img, (0, 0), 0.3 + 2.5 * s).astype(np.float32)
    x = x * (1 - 0.8 * np.clip(over, 0, 1)[..., None])
    spec = np.zeros((h, w), np.float32)
    for _ in range(int(3 * s) + 1):
        cv2.ellipse(spec, (int(rng.uniform(.2, .8) * w), int(rng.uniform(.2, .8) * h)),
                    (int(10 + 40 * s), int(5 + 15 * s)), rng.uniform(0, 180), 0, 360, 1.0, -1)
    spec = cv2.GaussianBlur(spec, (0, 0), 12) * 0.6 * s
    return np.clip(x + spec[..., None] * 255, 0, 255).astype(np.uint8)


def _lowlight(img, s, rng):  # under-exposure + sensor noise + JPEG
    x = img.astype(np.float32) * (1 - 0.7 * s) + rng.normal(0, 2 + 14 * s, img.shape)
    x = cv2.GaussianBlur(np.clip(x, 0, 255).astype(np.uint8), (0, 0), 0.3 + 1.5 * s)
    return cv2.imdecode(cv2.imencode('.jpg', x, [cv2.IMWRITE_JPEG_QUALITY, int(95 - 75 * s)])[1], 1)


FN = dict(blur=_blur, haze=_haze, illum=_illum, artifact=_artifact, lowlight=_lowlight)


def apply(img, t, s, rng):
    out = FN[t](img, s, rng)
    out[~fundus_mask(img)] = 0
    return out


class Degrader:
    def __init__(self):
        self.c = json.load(open(CALIB))

    def severity(self, t, rng):
        """Calibrated severity: human quality level -> real sharpness -> sharpness drop -> s."""
        c = self.c
        key = 'artifact' if t == 'artifact' else 'clarity'
        lv = rng.choice(c[key]['levels'], p=c[key]['probs'])
        drop = max(c['ref_sharp'] - rng.choice(c[key]['sharp'][str(lv)]), 0.)
        s = np.interp(drop, c['curve'][t]['drop'], c['curve'][t]['s'])
        return float(np.clip(s + rng.normal(0, .05), 0, 1))

    def sample(self, img, rng, calibrated=False, t=None):
        t = t or TYPES[rng.integers(len(TYPES))]
        return apply(img, t, self.severity(t, rng) if calibrated else rng.uniform(0, 1), rng)


def levels():
    """Benchmark severities per type. 'cal': L1-L4 match the median sharpness of real clarity 8/6/4/1
    images, L5 goes beyond the worst. 'fixed': calibration-free s = 0.2 ... 1.0."""
    c = json.load(open(CALIB))
    drops = [c['ref_sharp'] - np.median(c['clarity']['sharp'][str(v)]) for v in (8, 6, 4, 1)] + [1.1]
    lv = {}
    for t in TYPES:
        lv[('cal', t)] = [float(np.interp(d, c['curve'][t]['drop'], c['curve'][t]['s'])) for d in drops]
        lv[('fixed', t)] = [0.2, 0.4, 0.6, 0.8, 1.0]
    return lv


# ---------------------------------------------------------------- calibration
def _sharp_of(path):
    from data import read
    return sharpness(read(path))


def calibrate():
    from data import load_all, read
    d = load_all()
    with ProcessPoolExecutor(16) as ex:
        d['sharp'] = list(ex.map(_sharp_of, d.path, chunksize=16))
    d.to_csv(REAL_STATS, index=False)
    tr = d[d.split == 'train']  # calibration uses training labels only
    from scipy.stats import spearmanr
    for sp in ('train', 'test'):
        x = d[d.split == sp]
        print(f'{sp}: Spearman(sharpness, clarity) = {spearmanr(x.sharp, x.clarity)[0]:.3f}, '
              f'(sharpness, artefact) = {spearmanr(x.sharp, x.artifact)[0]:.3f}')
    best = tr[(tr.clarity == 10) & (tr.artifact == 0)]
    out = dict(ref_sharp=float(best.sharp.median()))
    for key, poor in (('clarity', [1, 4, 6, 8]), ('artifact', [4, 6, 8, 10])):
        sub = tr[tr[key].isin(poor)]
        vc = sub[key].value_counts(normalize=True).sort_index()
        out[key] = dict(levels=[int(v) for v in vc.index], probs=[float(p) for p in vc.values],
                        sharp={str(int(v)): sub[sub[key] == v].sharp.tolist() for v in vc.index})
    # severity -> mean sharpness drop, measured on high-quality training images
    rng = np.random.default_rng(0)
    imgs = [read(p) for p in best.sample(60, random_state=0).path]
    base = np.array([sharpness(im) for im in imgs])
    S = np.linspace(0, 1, 26) ** 2
    out['curve'] = {}
    for t in TYPES:
        drops = [float(np.mean(base - [sharpness(apply(im, t, s, rng)) for im in imgs])) for s in S]
        drops = np.maximum.accumulate(np.maximum(drops, 0))  # monotone for interpolation
        out['curve'][t] = dict(s=S.tolist(), drop=drops.tolist())
    json.dump(out, open(CALIB, 'w'))
    print('calibration saved:', CALIB)


if __name__ == '__main__':
    calibrate()
