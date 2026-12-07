"""Verify the completed experiment and atomically install both candidate weights."""
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    import torch
    from ultralytics import YOLO
    from trashsmart.regions import REGIONS
    from trashsmart.regions.model import load_model
    source=ROOT/'outputs/region-cascade-20261203/experiment'
    protocol=json.loads((source/'protocol.json').read_text())
    evaluation=json.loads((source/'evaluation.json').read_text())
    if protocol['status']!='complete' or evaluation['status']!='complete':raise ValueError('Experiment is incomplete')
    pairs=[(source/'detector/weights/best.pt',ROOT/'trashsmart/models/yolo11s-regions.pt',protocol['detectorSha256']),
           (source/'classifier/resnet50-regions.pth',ROOT/'trashsmart/models/resnet50-regions.pth',protocol['classifierSha256'])]
    if any(digest(src)!=expected for src,_,expected in pairs):raise ValueError('Checkpoint checksum mismatch')
    if evaluation['detectorSha256']!=pairs[0][2] or evaluation['classifier']['checkpointSha256']!=pairs[1][2]:raise ValueError('Evaluation does not match candidate weights')
    detector=YOLO(str(pairs[0][0]))
    if detector.model.yaml.get('scale')!='s' or list(detector.names.values())!=list(REGIONS):raise ValueError('Wrong YOLO architecture/classes')
    load_model(pairs[1][0],torch.device('cpu'))
    installed=[]
    for src,dest,expected in pairs:
        if dest.exists() and digest(dest)!=expected:
            raise ValueError(f'Different deployed checkpoint already exists: {dest}. Preserve it before changing release.')
        if not dest.exists():
            temporary=dest.with_suffix(dest.suffix+'.installing')
            shutil.copyfile(src,temporary)
            if digest(temporary)!=expected:raise ValueError('Copy checksum mismatch')
            os.replace(temporary,dest)
        installed.append(dict(file=str(dest.relative_to(ROOT)),sha256=expected))
    record=dict(installedAt=datetime.now(timezone.utc).isoformat(),models=installed,
        purpose='User-authorized side-by-side local trial',qualityLimitations=evaluation['limitations'])
    folder=ROOT/'outputs/dual-pipelines';folder.mkdir(exist_ok=True)
    (folder/'installed-models.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps(record),flush=True)


if __name__=='__main__':main()
