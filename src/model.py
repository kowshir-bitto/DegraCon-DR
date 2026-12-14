"""Backbone + linear CAM head, and the ordinal / consistency / CAM-stability losses."""
import timm, torch, torch.nn as nn, torch.nn.functional as F

NC = 5


class DRNet(nn.Module):
    """Per-location LayerNorm -> GAP -> linear, so CAM_c = w_c . f(x,y) is exact."""
    def __init__(self, backbone, pretrained=True, drop=0.3, img_size=384):
        super().__init__()
        kw = dict(img_size=img_size) if ('vit' in backbone or 'swin' in backbone) else {}
        self.body = timm.create_model(backbone, pretrained=pretrained, num_classes=0, global_pool='', **kw)
        c = self.body.num_features
        self.norm = nn.LayerNorm(c)
        self.drop = nn.Dropout(drop)
        self.fc = nn.Linear(c, NC)

    def features(self, x):
        f = self.body.forward_features(x)
        if f.ndim == 3:  # ViT tokens -> spatial map (drop prefix tokens)
            n = self.body.num_prefix_tokens
            f = f[:, n:]
            s = int(f.shape[1] ** .5)
            f = f.transpose(1, 2).reshape(f.shape[0], -1, s, s)
        elif f.shape[1] != self.fc.in_features:  # NHWC (swin)
            f = f.permute(0, 3, 1, 2)
        return self.norm(f.permute(0, 2, 3, 1)).permute(0, 3, 1, 2)

    def forward(self, x, return_fmap=False):
        f = self.features(x)
        logits = self.fc(self.drop(f.mean((2, 3))))
        return (logits, f) if return_fmap else logits

    def cam(self, f, cls):
        return torch.einsum('bchw,bc->bhw', f, self.fc.weight[cls])


def emd2(p, q):
    """Squared Earth Mover's Distance between ordinal distributions (B, C)."""
    return ((p.cumsum(1) - q.cumsum(1)) ** 2).sum(1)


def ordinal_loss(logits, y, alpha=1.0):
    p = logits.float().softmax(1)
    return F.cross_entropy(logits.float(), y) + alpha * emd2(p, F.one_hot(y, NC).float()).mean()


def consistency_loss(logits_c, logits_d, kind='emd'):
    pc = logits_c.float().softmax(1).detach()  # clean view is the anchor
    if kind == 'kl':
        return F.kl_div(logits_d.float().log_softmax(1), pc, reduction='batchmean')
    return emd2(pc, logits_d.float().softmax(1)).mean()


def cam_stability_loss(model, f_c, f_d, y):
    a = F.relu(model.cam(f_c.float(), y)).flatten(1).detach()
    b = F.relu(model.cam(f_d.float(), y)).flatten(1)
    return (1 - F.cosine_similarity(a + 1e-6, b + 1e-6, dim=1)).mean()
