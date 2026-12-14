"""Corruption benchmark on the test set + CAM stability, for every finished run.

Each test image is degraded with 5 types x 5 levels under two schemes (seeded, identical for all models):
  cal   : levels matched to real images of human clarity 8 / 6 / 4 / 1, plus one beyond the worst
  fixed : severity 0.2 ... 1.0 (calibration-free)
The degraded test sets are generated once and cached in cache/bench/ (shared by all models).
Writes runs/<run>/robust.csv.
"""
import zlib
from concurrent.futures import ProcessPoolExecutor
import cv2, numpy as np, pandas as pd, torch, torch.nn.functional as F
from torch.utils.data import Dataset, DataLoader
from sklearn.metrics import cohen_kappa_score, roc_auc_score
from config import RUNS, CACHE, INPUT, BACKBONES, parse_run
from data import load_split, read, to_tensor
from degrade import apply, levels
from model import DRNet

BENCH = CACHE / 'bench'


def degraded_image(r, t, s):
    """Seeded degradation, identical for every model (also used by xai.py)."""
    return apply(read(r.path), t, s, np.random.default_rng(zlib.crc32(f'{r.image_id}{t}{s:.4f}'.encode())))


def _bench_one(a):
    path, image_id, t, s = a
    img = read(path)
    if t:
        img = apply(img, t, s, np.random.default_rng(zlib.crc32(f'{image_id}{t}{s:.4f}'.encode())))
    return cv2.resize(img, (INPUT, INPUT), interpolation=cv2.INTER_AREA)


def bench_set(df, key, t=None, s=0.):
    f = BENCH / f'{key}.npy'
    if not f.exists():
        BENCH.mkdir(parents=True, exist_ok=True)
        with ProcessPoolExecutor(16) as ex:
            arr = np.stack(list(ex.map(_bench_one, [(r.path, r.image_id, t, s) for r in df.itertuples()], chunksize=8)))
        np.save(f, arr)
    return np.load(f, mmap_mode='r')


class ArrayDS(Dataset):
    def __init__(self, arr): self.arr = arr
    def __len__(self): return len(self.arr)
    def __getitem__(self, i): return to_tensor(np.array(self.arr[i]))


@torch.no_grad()
def run_condition(model, arr):
    P, Fm = [], []
    for x in DataLoader(ArrayDS(arr), 50, num_workers=6):
        x = x.cuda()
        with torch.autocast('cuda', torch.bfloat16):
            lg, f = model(x, return_fmap=True)  # no TTA here: 50 conditions x 14 models on a shared GPU
        P.append(lg.float().softmax(1).cpu()); Fm.append(f.float().cpu())
    return torch.cat(P).numpy(), torch.cat(Fm)


def cam_maps(model, fmaps, cls):
    return F.relu(torch.einsum('bchw,bc->bhw', fmaps, model.fc.weight.detach().float().cpu()[cls])).flatten(1)


def cam_stability(a, b):
    """Cosine similarity and top-20% IoU between clean and degraded CAMs."""
    cos = F.cosine_similarity(a + 1e-6, b + 1e-6, dim=1)
    k = int(0.2 * a.shape[1])
    ta = torch.zeros_like(a).scatter_(1, a.topk(k, 1).indices, 1)
    tb = torch.zeros_like(b).scatter_(1, b.topk(k, 1).indices, 1)
    return float(cos.mean()), float(((ta * tb).sum(1) / ((ta + tb) > 0).sum(1)).mean())


def metrics(y, p):
    pred = p.argmax(1)
    return dict(qwk=cohen_kappa_score(y, pred, weights='quadratic'), acc=float((pred == y).mean()),
                auc_ref=roc_auc_score(y >= 2, p[:, 2:].sum(1)))


def load_model(run_dir):
    b, _ = parse_run(run_dir.name)
    model = DRNet(BACKBONES[b], pretrained=False).cuda().eval()
    model.load_state_dict(torch.load(run_dir / 'best.pt'))
    return model


def evaluate(run_dir):
    model = load_model(run_dir)
    df = load_split('test'); y = df.dr.values
    p0, f0 = run_condition(model, bench_set(df, 'clean'))
    cls = torch.from_numpy(p0.argmax(1)); cam0 = cam_maps(model, f0, cls)
    rows = [dict(scheme='clean', type='clean', level=0, sev=0., **metrics(y, p0), cam_cos=1., cam_iou=1., flip=0.)]
    for (scheme, t), sv in levels().items():
        for L, s in enumerate(sv, 1):
            p, f = run_condition(model, bench_set(df, f'{scheme}_{t}_L{L}', t, s))
            cos, iou = cam_stability(cam0, cam_maps(model, f, cls))
            rows.append(dict(scheme=scheme, type=t, level=L, sev=s, **metrics(y, p), cam_cos=cos, cam_iou=iou,
                             flip=float((p.argmax(1) != p0.argmax(1)).mean())))
    r = pd.DataFrame(rows).assign(run=run_dir.name)
    r.to_csv(run_dir / 'robust.csv', index=False)
    print(f"{run_dir.name}: clean {rows[0]['qwk']:.4f} | cal-mean {r[r.scheme == 'cal'].qwk.mean():.4f} | "
          f"fixed-mean {r[r.scheme == 'fixed'].qwk.mean():.4f}", flush=True)


if __name__ == '__main__':
    df = load_split('test')
    bench_set(df, 'clean')
    for (scheme, t), sv in levels().items():
        for L, s in enumerate(sv, 1): bench_set(df, f'{scheme}_{t}_L{L}', t, s)
    for d in sorted(RUNS.glob('*/result.json')):
        if not (d.parent / 'robust.csv').exists():
            evaluate(d.parent)
