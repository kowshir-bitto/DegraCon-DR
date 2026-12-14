"""Train one (backbone, method) run; saves best-val checkpoint, test probabilities and cost metrics.

methods:  base      geometric aug, cross-entropy
          ord       + ordinal EMD loss
          rand      + random-severity corruption augmentation (corruption-aware training)
          cal       + quality-calibrated corruption augmentation
          cal_kl    + paired clean/degraded consistency (KL)
          cal_emd   + paired consistency (ordinal EMD)
          degracon  + CAM-stability loss  (full DegraCon-DR)
"""
import argparse, json, time, numpy as np, torch, torch.nn.functional as F
from torch.utils.data import DataLoader
from torch.utils.flop_counter import FlopCounterMode
from sklearn.metrics import cohen_kappa_score
from config import RUNS, EPOCHS, SEED, INPUT, BACKBONES, METHODS, run_name
from data import load_split, DRDataset
from degrade import Degrader
from model import DRNet, ordinal_loss, consistency_loss, cam_stability_loss


def qwk(y, p):
    return cohen_kappa_score(y, p, weights='quadratic')


@torch.no_grad()
def predict(model, loader, tta=True):
    model.eval(); P, Y = [], []
    for x, y in loader:
        x = x.cuda(non_blocking=True).to(memory_format=torch.channels_last)
        with torch.autocast('cuda', torch.bfloat16):
            p = model(x).float().softmax(1)
            if tta: p = (p + model(x.flip(3)).float().softmax(1)) / 2
        P.append(p.cpu()); Y.append(y)
    return torch.cat(P).numpy(), torch.cat(Y).numpy()


@torch.no_grad()
def cost(model):
    model.eval()
    x = torch.randn(1, 3, INPUT, INPUT, device='cuda')
    with FlopCounterMode(display=False) as fc:
        model(x)
    xb = torch.randn(32, 3, INPUT, INPUT, device='cuda').to(memory_format=torch.channels_last)
    with torch.autocast('cuda', torch.bfloat16):
        for _ in range(3): model(xb)
        torch.cuda.synchronize(); t = time.time()
        for _ in range(5): model(xb)
        torch.cuda.synchronize()
    return dict(params_M=sum(p.numel() for p in model.parameters()) / 1e6,
                gflops=fc.get_total_flops() / 2e9, ms_per_img=(time.time() - t) / (5 * 32) * 1e3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--backbone', default='convnext_t', choices=list(BACKBONES))
    ap.add_argument('--method', default='degracon', choices=list(METHODS))
    ap.add_argument('--epochs', type=int, default=EPOCHS)
    ap.add_argument('--bs', type=int, default=16)
    ap.add_argument('--lr', type=float, default=1e-4)
    ap.add_argument('--lam_cons', type=float, default=1.0)
    ap.add_argument('--lam_cam', type=float, default=0.5)
    a = ap.parse_args()
    torch.manual_seed(SEED); np.random.seed(SEED)
    out = RUNS / run_name(a.backbone, a.method)
    out.mkdir(parents=True, exist_ok=True)

    tr, va, te = (load_split(s) for s in ('train', 'val', 'test'))
    mode = METHODS[a.method]
    paired = mode == 'pair_cal'
    dl = DataLoader(DRDataset(tr, mode, Degrader()), a.bs, shuffle=True, num_workers=12,
                    drop_last=True, pin_memory=True, persistent_workers=True)
    dv = DataLoader(DRDataset(va), 32, num_workers=8)
    dt = DataLoader(DRDataset(te), 32, num_workers=8)

    model = DRNet(BACKBONES[a.backbone]).cuda().to(memory_format=torch.channels_last)
    head = [p for n, p in model.named_parameters() if not n.startswith('body.')]
    opt = torch.optim.AdamW([{'params': model.body.parameters(), 'lr': a.lr},
                             {'params': head, 'lr': a.lr * 10}], weight_decay=0.05)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, [a.lr, a.lr * 10], total_steps=a.epochs * len(dl), pct_start=0.05)

    best, log = -1, []
    for ep in range(a.epochs):
        model.train(); t0 = time.time(); tot = 0
        for b in dl:
            if paired:
                xc, xd, y = (t.cuda(non_blocking=True) for t in b)
                with torch.autocast('cuda', torch.bfloat16):
                    logits, f = model(torch.cat([xc, xd]).to(memory_format=torch.channels_last), return_fmap=True)
                lc, ld = logits.chunk(2); fc, fd = f.chunk(2)
                loss = ordinal_loss(lc, y) + ordinal_loss(ld, y)
                loss = loss + a.lam_cons * consistency_loss(lc, ld, 'kl' if a.method == 'cal_kl' else 'emd')
                if a.method == 'degracon':
                    loss = loss + a.lam_cam * cam_stability_loss(model, fc, fd, y)
            else:
                x, y = (t.cuda(non_blocking=True) for t in b)
                with torch.autocast('cuda', torch.bfloat16):
                    logits = model(x.to(memory_format=torch.channels_last))
                loss = F.cross_entropy(logits.float(), y) if a.method == 'base' else ordinal_loss(logits, y)
            opt.zero_grad(set_to_none=True); loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step(); sched.step(); tot += loss.item()
        pv, yv = predict(model, dv, tta=False)
        k = qwk(yv, pv.argmax(1))
        log.append(dict(ep=ep, loss=tot / len(dl), val_qwk=k, sec=time.time() - t0))
        print(json.dumps(log[-1]), flush=True)
        if k > best:
            best = k; torch.save(model.state_dict(), out / 'best.pt')

    model.load_state_dict(torch.load(out / 'best.pt'))
    pv, yv = predict(model, dv); pt, yt = predict(model, dt)
    np.savez(out / 'preds.npz', val_p=pv, val_y=yv, test_p=pt, test_y=yt, test_id=te.image_id.values)
    res = dict(name=out.name, **vars(a), best_val_qwk=best, test_qwk=qwk(yt, pt.argmax(1)),
               test_acc=float((pt.argmax(1) == yt).mean()), **cost(model))
    json.dump(dict(result=res, log=log), open(out / 'result.json', 'w'), indent=1)
    print('RESULT', json.dumps(res))


if __name__ == '__main__':
    main()
