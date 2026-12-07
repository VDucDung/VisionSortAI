"""Source-labelled paper/plastic pilot. Not a production readiness benchmark.

Split by brand, retain source declarations (not claimed physical verification),
reject a visibly printed can, and keep this head separate from deployed weights.
"""
import copy
import hashlib
import json
from pathlib import Path
import sys
import torch
from torch import nn
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from trashsmart.regions.model import load_model
from trashsmart.regions.training import score
from trashsmart.shared.preprocessing import ResNetEvalTransform
from trashsmart.regions.data import write,sha


def main():
    torch.set_num_threads(4);torch.manual_seed(42)
    parent=ROOT/'outputs/classifier-recovery-20261205';review=parent/'public-label-review';output=parent/'label-pilot'
    output.mkdir(parents=True,exist_ok=True)
    if (output/'evaluation.json').exists():raise ValueError('Completed pilot exists; do not overwrite')
    products={}
    for path in (parent/'public-source-probe').glob('*.json'):
        if path.name=='summary.json':continue
        for product in json.loads(path.read_text(encoding='utf-8')).get('products',[]):products[product['code']]=product
    rows=[]
    for line in (review/'review.jsonl').read_text(encoding='utf-8').splitlines():
        row=json.loads(line);code=row['groupId'].split(':')[1]
        if code=='8008440246004':continue  # Asahi can: printed graphics, no applied label in this photo.
        brand=products[code].get('brands','').split(',')[0].strip().lower()
        # Innocent contains declarations for both materials. All its SKUs stay
        # in validation. Three independent brands form the small pilot test.
        split='val' if brand=='innocent' else 'test' if brand in {'duvel','volvic','evian'} else 'train'
        row.update(brand=brand,split=split,target=('paper','plastic').index(row['proposedMaterial']),
            targetBasis='PUBLIC_COMPONENT_METADATA',physicalMaterialVerified=False)
        rows.append(row)
    write(output/'manifest.json',dict(sourceType='Open Food Facts explicit packaging component declaration',
        notPhysicalVerification=True,splitPolicy='brand disjoint',records=rows))
    model_path=ROOT/'trashsmart/models/resnet50-regions.pth'
    model=load_model(model_path,'cpu');transform=ResNetEvalTransform();features=[]
    with torch.inference_mode():
        for row in rows:
            with Image.open(review/row['crop']) as image:batch=transform(image).unsqueeze(0)
            features.append(model.backbone(batch).flatten(1).clone())
    x=torch.cat(features).clone();y=torch.tensor([r['target'] for r in rows])
    masks={s:torch.tensor([r['split']==s for r in rows]) for s in ('train','val','test')}
    for split,mask in masks.items():
        if len(set(y[mask].tolist()))!=2:raise ValueError('Every split needs both materials')
    def metrics(layer,split):
        with torch.inference_mode():return score(layer(x[masks[split]]),y[masks[split]],('paper','plastic'))
    layer=nn.Linear(2048,2)
    layer.load_state_dict(dict(weight=model.material_head.weight.detach()[[2,3]].clone(),bias=model.material_head.bias.detach()[[2,3]].clone()))
    baseline=metrics(layer,'val');best=baseline;best_state=copy.deepcopy(layer.state_dict());best_epoch=0;history=[]
    optimizer=torch.optim.AdamW(layer.parameters(),lr=.0003,weight_decay=.01)
    for epoch in range(1,101):
        optimizer.zero_grad();loss=nn.functional.cross_entropy(layer(x[masks['train']]),y[masks['train']]);loss.backward();optimizer.step()
        validation=metrics(layer,'val');history.append(dict(epoch=epoch,loss=float(loss.detach()),validation=validation))
        if validation['macroF1']>best['macroF1']:
            best=validation;best_state=copy.deepcopy(layer.state_dict());best_epoch=epoch
        if epoch-best_epoch>=20:break
    layer.load_state_dict(best_state)
    checkpoint=output/'label-material-pilot.pth'
    torch.save(dict(architecture='LabelMaterialHeadOnFrozenRegionResNet50',classes=['paper','plastic'],
        backboneCheckpointSha256=sha(model_path),headStateDict=best_state,selectedEpoch=best_epoch,
        selectedOn='validation-macroF1',sourceLabels='PUBLIC_COMPONENT_METADATA',productionReady=False),checkpoint)
    counts={s:dict(crops=int(m.sum()),products=len({r['groupId'] for r in rows if r['split']==s}),
        brands=sorted({r['brand'] for r in rows if r['split']==s})) for s,m in masks.items()}
    report=dict(status='complete',baselineValidation=baseline,validation=best,test=metrics(layer,'test'),
        counts=counts,history=history,selectedEpoch=best_epoch,checkpointSha256=sha(checkpoint),productionReady=False,
        limitations='Tiny source-declared label set. Brand-disjoint but not physical verification. Not enough independent validation/test products for production claims.')
    write(output/'evaluation.json',report)
    print(json.dumps(dict(counts=counts,selectedEpoch=best_epoch,validation=best,test=report['test'],productionReady=False)),flush=True)


if __name__=='__main__':main()
