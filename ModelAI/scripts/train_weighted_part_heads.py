"""Train small part-material heads on one frozen ResNet50 backbone.

Select architecture/epoch/threshold with validation only. Evaluate test once.
Serving weights are never overwritten. Source declarations remain attributed.
"""
import copy
import argparse
from collections import Counter
import json
import random
from pathlib import Path
import sys
import time
import torch
from torch import nn
from PIL import Image,ImageEnhance,ImageOps
from torch.utils.data import Dataset,DataLoader

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from trashsmart.regions.model import load_model
from trashsmart.regions.training import score
from trashsmart.regions.data import write,sha
from trashsmart.shared.preprocessing import ResNetEvalTransform


class Crops(Dataset):
    def __init__(self,root,rows):self.root=root;self.rows=rows;self.transform=ResNetEvalTransform()
    def __len__(self):return len(self.rows)
    def __getitem__(self,index):
        row=self.rows[index]
        with Image.open(self.root/row['image']) as raw:image=raw.convert('RGB')
        if row.get('augmentation',0):
            rng=random.Random(42+index)
            if rng.random()<.5:image=ImageOps.mirror(image)
            image=image.rotate(rng.uniform(-12,12),resample=Image.Resampling.BICUBIC,expand=True,fillcolor='white')
            image=ImageEnhance.Brightness(image).enhance(rng.uniform(.8,1.2))
            image=ImageEnhance.Contrast(image).enhance(rng.uniform(.85,1.15))
        return self.transform(image)


def make_head(architecture):
    return nn.Linear(2048,2) if architecture=='linear' else nn.Sequential(nn.Linear(2048,128),nn.ReLU(),nn.Dropout(.2),nn.Linear(128,2))


def calibration(logits,targets):
    confidence,prediction=logits.softmax(1).max(1)
    for threshold in (.5,.55,.6,.65,.7,.75,.8,.85,.9,.95):
        accepted=confidence>=threshold
        if float(accepted.float().mean())<.25 or int(accepted.sum())<6:continue
        precision=float((prediction[accepted]==targets[accepted]).float().mean())
        each=[]
        for k in range(2):
            predicted=accepted&(prediction==k)
            each.append(float((prediction[predicted]==targets[predicted]).float().mean()) if int(predicted.sum())>=2 else 0.)
        if precision>=.85 and min(each)>=.75:return dict(threshold=threshold,accepted=int(accepted.sum()),precision=precision,coverage=float(accepted.float().mean()))
    return None


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset-name',default='weighted-part-dataset')
    parser.add_argument('--output-name',default='weighted-heads')
    parser.add_argument('--parts',nargs='+',choices=('label','cap'),default=('label','cap'))
    parser.add_argument('--augmentations',type=int,default=0)
    args=parser.parse_args()
    torch.set_num_threads(4);torch.manual_seed(42)
    parent=ROOT/'outputs/classifier-recovery-20261205';data=parent/args.dataset_name;out=parent/args.output_name
    if any(p.parent.resolve()!=parent.resolve() for p in (data,out)):raise ValueError('Experiment paths must be direct children')
    out.mkdir(parents=True,exist_ok=True)
    if (out/'evaluation.json').exists():
        print((out/'evaluation.json').read_text(encoding='utf-8'));return
    dataset_sha=sha(data/'manifest.json');manifest=json.loads((data/'manifest.json').read_text(encoding='utf-8'))
    # Remove photographs/products already inspected in the tiny earlier pilot.
    prior=parent/'public-label-review/review.jsonl'
    prior_codes={json.loads(line)['groupId'].split(':')[1] for line in prior.read_text(encoding='utf-8').splitlines()}
    rows=[r for r in manifest['records'] if r['productCode'] not in prior_codes and r['region'] in args.parts]
    training_rows=[r for r in rows if r['split']=='train']
    for variant in range(1,args.augmentations+1):
        rows.extend(dict(r,augmentation=variant) for r in training_rows)
    base=ROOT/'trashsmart/models/resnet50-regions.pth';base_sha=sha(base);model=load_model(base,'cpu')
    report=dict(status='training',baseCheckpointSha256=base_sha,datasetSha256=dataset_sha,
        source='Open Food Facts component declarations with reported weights; official photographs',
        priorPilotProductsExcluded=True,splitPolicy=manifest['splitPolicy'],heads={},autoDeployed=False,
        trainingAugmentations=args.augmentations,validationTestAugmentations=0,
        benchmarkPreviouslyEvaluated=manifest.get('benchmarkPreviouslyEvaluated',False))
    features_file=out/'features.pt'
    if features_file.exists():
        cached=torch.load(features_file,map_location='cpu',weights_only=True)
        if cached['datasetSha256']!=dataset_sha or cached['baseCheckpointSha256']!=base_sha or len(rows)!=len(cached['x']):raise ValueError('Feature cache mismatch')
        features=cached['x']
    else:
        features=[];loader=DataLoader(Crops(data,rows),batch_size=16,num_workers=0)
        with torch.inference_mode():
            for batch,images in enumerate(loader,1):
                features.append(model.backbone(images).flatten(1).clone())
                write(out/'progress.json',dict(status='extracting-features',batch=batch,batches=len(loader)))
        features=torch.cat(features).clone()
        torch.save(dict(x=features,datasetSha256=dataset_sha,baseCheckpointSha256=base_sha),features_file)
    features=features.clone()
    approved={};states={}
    for region,classes in (('label',('paper','plastic')),('cap',('metal','plastic'))):
        if region not in args.parts:continue
        ids=[i for i,r in enumerate(rows) if r['region']==region]
        y=torch.tensor([classes.index(rows[i]['material']) for i in ids]);x=features[ids]
        masks={split:torch.tensor([rows[i]['split']==split for i in ids]) for split in ('train','val','test')}
        originals=torch.tensor([not rows[i].get('augmentation',0) for i in ids])
        counts={s:{k:int((y[m&originals]==j).sum()) for j,k in enumerate(classes)} for s,m in masks.items()}
        minimums={'train':15,'val':5,'test':5}
        if any(min(counts[s].values())<minimums[s] for s in counts):
            report['heads'][region]=dict(status='insufficient-support',counts=counts);continue
        best_f1=-1.;best_state=None;best_architecture=None;best_epoch=0;trials=[]
        for architecture in ('linear','mlp128'):
            torch.manual_seed(42);head=make_head(architecture)
            if architecture=='linear':
                indices=[('glass','metal','paper','plastic').index(k) for k in classes]
                head.load_state_dict(dict(weight=model.material_head.weight.detach()[indices].clone(),bias=model.material_head.bias.detach()[indices].clone()))
            optimizer=torch.optim.AdamW(head.parameters(),lr=.0003,weight_decay=.001)
            training_y=y[masks['train']];training_x=x[masks['train']]
            class_counts=torch.bincount(training_y,minlength=2).float();weights=(class_counts.sum()/class_counts).sqrt();weights/=weights.mean()
            local_best=-1;local_epoch=0;history=[]
            for epoch in range(1,101):
                head.train()
                for batch_ids in torch.randperm(len(training_y)).split(32):
                    optimizer.zero_grad();loss=nn.functional.cross_entropy(head(training_x[batch_ids]),training_y[batch_ids],weight=weights)
                    loss.backward();optimizer.step()
                head.eval()
                with torch.inference_mode():validation=score(head(x[masks['val']]),y[masks['val']],classes)
                history.append(dict(epoch=epoch,validation=validation))
                if validation['macroF1']>local_best:local_best=validation['macroF1'];local_epoch=epoch
                if validation['macroF1']>best_f1:
                    best_f1=validation['macroF1'];best_state=copy.deepcopy(head.state_dict());best_architecture=architecture;best_epoch=epoch
                write(out/'progress.json',dict(status='training-head',region=region,architecture=architecture,epoch=epoch,bestValidationMacroF1=best_f1))
                if epoch-local_epoch>=15:break
            trials.append(dict(architecture=architecture,history=history))
        head=make_head(best_architecture);head.load_state_dict(best_state);head.eval()
        with torch.inference_mode():
            validation_logits=head(x[masks['val']]);test_logits=head(x[masks['test']])
        validation=score(validation_logits,y[masks['val']],classes)
        operating=calibration(validation_logits,y[masks['val']])
        test=score(test_logits,y[masks['test']],classes)
        tested=None;eligible=False
        if operating:
            confidence,prediction=test_logits.softmax(1).max(1);accepted=confidence>=operating['threshold']
            tested=dict(accepted=int(accepted.sum()),coverage=float(accepted.float().mean()),
                precision=float((prediction[accepted]==y[masks['test']][accepted]).float().mean()) if accepted.any() else 0.)
            eligible=(test['accuracy']>=.7 and test['macroF1']>=.65 and tested['precision']>=.8 and tested['coverage']>=.25)
        details=dict(status='validated' if eligible else 'quality-gate-failed',counts=counts,architecture=best_architecture,selectedEpoch=best_epoch,
            trainingExamples=int(masks['train'].sum()),validation=validation,operating=operating,test=test,testOperating=tested,trials=trials)
        report['heads'][region]=details
        torch.save(dict(architecture=best_architecture,classes=list(classes),state_dict=best_state),out/(region+'-head.pth'))
        if eligible:
            approved[region]=dict(architecture=best_architecture,classes=list(classes),threshold=operating['threshold'],validated=True,
                trainingSource='OFF_DECLARED_COMPONENT_WITH_REPORTED_WEIGHT',datasetSha256=dataset_sha)
            states[region]=best_state
        print(json.dumps(dict(region=region,status=details['status'],counts=counts,validation=validation,test=test,operating=tested)),flush=True)
    report['status']='complete';report['deploymentEligible']=bool(approved)
    if approved:
        payload=torch.load(base,map_location='cpu',weights_only=True)
        payload['partMaterialHeads']=approved
        payload['materialSupportedRegions']=sorted(set(payload['materialSupportedRegions'])|set(approved))
        payload['version']='resnet50-weighted-parts-20261205'
        payload['labelMaterialAvailable']='label' in approved
        for region,state in states.items():
            for key,value in state.items():payload['state_dict']['part_material_heads.'+region+'.'+key]=value
        checkpoint=out/'resnet50-regions-parts.pth';torch.save(payload,checkpoint)
        # Verify the production loader accepts exactly the selected heads.
        loaded=load_model(checkpoint,'cpu');assert set(loaded.part_material_heads)==set(approved)
        report['checkpointSha256']=sha(checkpoint)
    write(out/'evaluation.json',report);write(out/'progress.json',dict(status='complete',deploymentEligible=bool(approved)))
    print(json.dumps(dict(status='complete',deploymentEligible=bool(approved),approvedHeads=list(approved))),flush=True)


if __name__=='__main__':main()
