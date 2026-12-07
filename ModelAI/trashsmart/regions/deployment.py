"""Resolve the explicitly installed classifier without modifying baseline weights."""
import hashlib
import json
from pathlib import Path


def selected_classifier(models_dir):
    models_dir=Path(models_dir)
    pointer=models_dir/'region-classifier-active.json'
    if not pointer.exists():return models_dir/'resnet50-regions.pth'
    release=json.loads(pointer.read_text(encoding='utf-8'))
    name=release['file']
    if Path(name).name!=name or not name.endswith('.pth'):
        raise ValueError('Invalid active region classifier filename')
    checkpoint=models_dir/name
    if hashlib.sha256(checkpoint.read_bytes()).hexdigest()!=release['sha256']:
        raise ValueError('Active region classifier checksum mismatch')
    return checkpoint
