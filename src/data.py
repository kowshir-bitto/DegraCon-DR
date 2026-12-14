"""DeepDRiD regular-fundus loading, preprocessing cache and Dataset."""
import os
from concurrent.futures import ProcessPoolExecutor
import cv2, numpy as np, pandas as pd, torch
from torch.utils.data import Dataset
from config import DATA, CACHE, IMG, INPUT

MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


def load_split(split):
    if split in ('train', 'val'):
        name = 'training' if split == 'train' else 'validation'
        d = pd.read_csv(DATA / split / f'regular-fundus-{name}.csv')
        d['dr'] = d.left_eye_DR_Level.fillna(d.right_eye_DR_Level).astype(int)
    else:
        d = pd.read_excel(DATA / 'test' / 'Challenge1_labels.xlsx').rename(columns={'DR_Levels': 'dr'})
        d = d.merge(pd.read_excel(DATA / 'test' / 'Challenge2_labels.xlsx'), on='image_id')
        d['patient_id'] = d.image_id.str.split('_').str[0].astype(int)
    d = d.rename(columns={'Overall quality': 'quality', 'Clarity': 'clarity',
                          'Field definition': 'field', 'Artifact': 'artifact'})
    d['src'] = [str(DATA / split / 'Images' / str(p) / f'{i}.jpg') for p, i in zip(d.patient_id, d.image_id)]
    d['path'] = [str(CACHE / f'{i}.png') for i in d.image_id]
    d['split'] = split
    return d[['image_id', 'patient_id', 'dr', 'quality', 'clarity', 'field', 'artifact',
              'src', 'path', 'split']].reset_index(drop=True)


def load_all():
    return pd.concat([load_split(s) for s in ('train', 'val', 'test')], ignore_index=True)


def crop_fundus(img, size=IMG):
    """Crop to the circular fundus region, pad to square, resize."""
    ys, xs = np.where(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) > 15)
    if len(xs):
        img = img[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = img.shape[:2]
    s = max(h, w)
    out = np.zeros((s, s, 3), np.uint8)
    out[(s - h) // 2:(s - h) // 2 + h, (s - w) // 2:(s - w) // 2 + w] = img
    return cv2.resize(out, (size, size), interpolation=cv2.INTER_AREA)


def _cache_one(a):
    src, dst = a
    img = cv2.cvtColor(cv2.imread(src), cv2.COLOR_BGR2RGB)
    cv2.imwrite(dst, cv2.cvtColor(crop_fundus(img), cv2.COLOR_RGB2BGR))


def build_cache():
    CACHE.mkdir(exist_ok=True)
    d = load_all()
    todo = [(s, p) for s, p in zip(d.src, d.path) if not os.path.exists(p)]
    with ProcessPoolExecutor(16) as ex:
        list(ex.map(_cache_one, todo, chunksize=8))
    print(f'cache: {len(d)} images ({len(todo)} new)')


def read(path):
    return cv2.cvtColor(cv2.imread(path), cv2.COLOR_BGR2RGB)


def to_tensor(img):
    if img.shape[0] != INPUT:
        img = cv2.resize(img, (INPUT, INPUT), interpolation=cv2.INTER_AREA)
    x = (img.astype(np.float32) / 255. - MEAN) / STD
    return torch.from_numpy(x.transpose(2, 0, 1))


def geo_aug(img, rng):
    """Flips, rotation, scale and mild brightness jitter (shared by the clean/degraded pair)."""
    if rng.random() < .5: img = img[:, ::-1]
    if rng.random() < .5: img = img[::-1]
    M = cv2.getRotationMatrix2D((IMG / 2, IMG / 2), rng.uniform(-180, 180), rng.uniform(.9, 1.1))
    img = cv2.warpAffine(np.ascontiguousarray(img), M, (IMG, IMG), borderValue=0)
    return np.clip(img.astype(np.float32) * rng.uniform(.9, 1.1) + rng.uniform(-10, 10), 0, 255).astype(np.uint8)


class DRDataset(Dataset):
    """mode: 'eval' | 'base' (geometric aug) | 'rand' / 'cal' (corruption aug, 50%) |
    'pair_cal' (returns clean + calibrated-degraded view of the same augmented image)."""
    def __init__(self, df, mode='eval', degrader=None):
        self.df, self.mode, self.deg = df.reset_index(drop=True), mode, degrader

    def __len__(self):
        return len(self.df)

    def __getitem__(self, i):
        r = self.df.iloc[i]
        img, y = read(r.path), torch.tensor(r.dr)
        if self.mode == 'eval':
            return to_tensor(img), y
        rng = np.random.default_rng()
        img = geo_aug(img, rng)
        if self.mode == 'base':
            return to_tensor(img), y
        deg = self.deg.sample(img, rng, calibrated=self.mode.endswith('cal'))
        if self.mode == 'pair_cal':
            return to_tensor(img), to_tensor(deg), y
        return to_tensor(deg if rng.random() < .5 else img), y


if __name__ == '__main__':
    build_cache()
