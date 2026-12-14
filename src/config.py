"""Paths and experiment settings shared by every script."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'deepdrid'
CACHE = ROOT / 'cache'          # 512 px preprocessed images + calibration files
RUNS = ROOT / 'runs'            # checkpoints, predictions, logs
FIGS = ROOT / 'results' / 'figures'
TABLES = ROOT / 'results' / 'tables'
CALIB = CACHE / 'calib.json'
REAL_STATS = CACHE / 'real_stats.csv'

IMG = 512       # cache / degradation resolution (calibration is defined at this scale)
INPUT = 384     # network input resolution
EPOCHS = 20
SEED = 0

BACKBONES = {
    'resnet50': 'resnet50.a1_in1k',
    'densenet121': 'densenet121.tv_in1k',
    'effnet_b3': 'efficientnet_b3.ra2_in1k',
    'vit_s': 'vit_small_patch16_384.augreg_in21k_ft_in1k',
    'swin_t': 'swin_tiny_patch4_window7_224.ms_in22k_ft_in1k',
    'convnext_t': 'convnext_tiny.fb_in22k_ft_in1k',
}
BACKBONE_NAMES = dict(resnet50='ResNet-50', densenet121='DenseNet-121', effnet_b3='EfficientNet-B3',
                      vit_s='ViT-S/16', swin_t='Swin-T', convnext_t='ConvNeXt-T')

# training method -> dataset mode
METHODS = dict(base='base', ord='base', rand='rand', cal='cal',
               cal_kl='pair_cal', cal_emd='pair_cal', degracon='pair_cal')
METHOD_NAMES = dict(base='Baseline (CE)', ord='+ Ordinal EMD loss', rand='+ Random corruption aug.',
                    cal='+ Calibrated corruption aug.', cal_kl='+ Consistency (KL)',
                    cal_emd='+ Consistency (ordinal EMD)', degracon='DegraCon-DR (full)')


def run_name(backbone, method):
    return f'{backbone}-{method}'


def parse_run(name):
    b, m = name.split('-', 1)
    return b, m
