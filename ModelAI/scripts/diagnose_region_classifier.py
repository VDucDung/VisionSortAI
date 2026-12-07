"""Reproduce classifier coverage from frozen feature caches, without touching weights."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import torch

ROOT = Path(__file__).resolve().parents[1]


def main():
    import sys
    sys.path.insert(0, str(ROOT))
    from trashsmart.regions import OBJECTS, MATERIALS
    from trashsmart.regions.model import load_model
    from trashsmart.regions.training import score
    from trashsmart.regions.data import sha
    from trashsmart.shared import resnet_config
    parser = argparse.ArgumentParser()
    parser.add_argument('--experiment', type=Path, default=ROOT/'outputs/region-cascade-20261203')
    parser.add_argument('--output', type=Path, default=ROOT/'outputs/classifier-recovery-20261205')
    args = parser.parse_args()
    torch.set_num_threads(4)
    data=args.experiment/'training-data'
    experiment=args.experiment/'experiment/classifier'
    manifest=json.loads((data/'manifest.json').read_text(encoding='utf-8'))
    model=load_model(experiment/'resnet50-regions.pth','cpu')
    coverage={}
    for split in ('train','val','test'):
        rows=[r for r in manifest['cropRecords'] if r['split']==split]
        semantic=Counter();materials=defaultdict(Counter)
        for row in rows:
            if row['objectTarget']>=0:semantic[OBJECTS[row['objectTarget']]]+=1
            region='cap' if row['objectTarget']==OBJECTS.index('cap') else row['region']
            if row['materialTarget']>=0:materials[region][MATERIALS[row['materialTarget']]]+=1
        coverage[split]=dict(crops=len(rows),semantic=dict(semantic),materialByRegion={k:dict(v) for k,v in materials.items()})
    cache=torch.load(experiment/'features-val.pt',map_location='cpu',weights_only=True)
    assert cache['datasetSha256']==sha(data/'manifest.json')
    with torch.inference_mode():logits=model.classify_features(cache['x'])
    validation={}
    for head,classes in [('object',OBJECTS),('material',MATERIALS)]:
        valid=cache[head]>=0
        probability=logits[head].softmax(1)
        confidence,prediction=probability.max(1)
        accepted=valid & (confidence>=.5)
        validation[head]=dict(**score(logits[head],cache[head],classes),
            acceptedAtHalf=int(accepted.sum()),acceptedAccuracy=float((prediction[accepted]==cache[head][accepted]).float().mean()))
    report=dict(datasetSha256=sha(data/'manifest.json'),checkpointSha256=sha(experiment/'resnet50-regions.pth'),
        materialSupportedRegions=model.material_supported_regions,trainingMode='frozen ImageNet backbone; two linear heads',
        preprocessing=dict(inputSize=resnet_config.RESNET_INPUT_SIZE,lowLight=resnet_config.FIX_LOW_LIGHT,motionBlur=resnet_config.FIX_MOTION_BLUR),
        coverage=coverage,validation=validation)
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'diagnosis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(coverage=coverage,validation={k:{f:v[f] for f in ('samples','accuracy','macroF1','acceptedAtHalf','acceptedAccuracy')} for k,v in validation.items()}),ensure_ascii=True),flush=True)


if __name__=='__main__':main()
