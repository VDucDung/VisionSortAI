"""Try independent, balanced ResNet heads on the frozen train/val features.

No artificial material labels, no detector changes, no automatic deployment.
Test features are read only after the validation-selected checkpoint is saved.
"""
import copy
import json
from pathlib import Path
import sys
import torch
from torch import nn

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from trashsmart.regions import OBJECTS,MATERIALS
from trashsmart.regions.training import score
from trashsmart.regions.data import sha,write


def evaluate(layer,x,y,classes):
    with torch.inference_mode():
        logits=layer(x);confidence,prediction=logits.softmax(1).max(1)
    valid=y>=0;accepted=valid&(confidence>=.5)
    return dict(**score(logits,y,classes),accepted=int(accepted.sum()),
        acceptedAccuracy=float((prediction[accepted]==y[accepted]).float().mean()) if accepted.any() else None)


def main():
    torch.set_num_threads(4);torch.manual_seed(42)
    experiment=ROOT/'outputs/region-cascade-20261203'
    data=experiment/'training-data';original=experiment/'experiment/classifier'
    output=ROOT/'outputs/classifier-recovery-20261205/head-experiment'
    output.mkdir(parents=True,exist_ok=True)
    if (output/'evaluation.json').exists():raise ValueError('Completed experiment exists; do not overwrite it')
    manifest=json.loads((data/'manifest.json').read_text(encoding='utf-8'))
    dataset_sha=sha(data/'manifest.json')
    payload=torch.load(original/'resnet50-regions.pth',map_location='cpu',weights_only=True)
    if payload['datasetSha256']!=dataset_sha:raise ValueError('Dataset checksum changed')
    cache={}
    for split in ('train','val'):
        cache[split]=torch.load(original/f'features-{split}.pt',map_location='cpu',weights_only=True)
        rows=[r for r in manifest['cropRecords'] if r['split']==split]
        if cache[split]['datasetSha256']!=dataset_sha or len(rows)!=len(cache[split]['x']):raise ValueError('Feature cache mismatch')
        for head in ('object','material'):
            if cache[split][head].tolist()!=[r[head+'Target'] for r in rows]:raise ValueError('Target order changed')
        cache[split]['rows']=rows
    configs=[dict(name='uniform',lr=.0003,balance=False,capBoost=1),
             dict(name='sqrt-balanced',lr=.0003,balance=True,capBoost=1),
             dict(name='cap-balanced',lr=.0003,balance=True,capBoost=4)]
    report=dict(datasetSha256=dataset_sha,sourceCheckpointSha256=sha(original/'resnet50-regions.pth'),
        protocol='Train only original train features; independently select each head on validation macroF1 with non-regression guards; test once after selection',
        missingLabelMaterialIsNotFilled=True,headResults={})
    selected={}
    for head,classes in (('object',OBJECTS),('material',MATERIALS)):
        layer=nn.Linear(2048,len(classes))
        layer.load_state_dict({k:payload['state_dict'][head+'_head.'+k] for k in ('weight','bias')})
        baseline=evaluate(layer,cache['val']['x'],cache['val'][head],classes)
        best=baseline;best_state=copy.deepcopy(layer.state_dict());choice=dict(name='original',epoch=payload['selectedEpoch'])
        candidates=[]
        for config in configs:
            if head=='object' and config['name']=='cap-balanced':continue
            torch.manual_seed(42)
            layer.load_state_dict({k:payload['state_dict'][head+'_head.'+k] for k in ('weight','bias')})
            valid=cache['train'][head]>=0;x=cache['train']['x'][valid];y=cache['train'][head][valid]
            counts=torch.bincount(y,minlength=len(classes)).float().clamp_min(1)
            weights=counts.sum().div(counts).sqrt() if config['balance'] else torch.ones(len(classes))
            weights/=weights.mean()
            sample_weights=torch.ones(len(y))
            if head=='material' and config['capBoost']>1:
                indices=valid.nonzero().flatten().tolist()
                for j,i in enumerate(indices):
                    row=cache['train']['rows'][i]
                    if row['region']=='cap' or row['objectTarget']==OBJECTS.index('cap'):sample_weights[j]=config['capBoost']
            optimizer=torch.optim.AdamW(layer.parameters(),lr=config['lr'],weight_decay=.0001)
            local_best=-1;local_epoch=0;history=[]
            for epoch in range(1,61):
                layer.train()
                for ids in torch.randperm(len(y)).split(128):
                    optimizer.zero_grad()
                    loss=nn.functional.cross_entropy(layer(x[ids]),y[ids],weight=weights,reduction='none')
                    loss=(loss*sample_weights[ids]).sum()/sample_weights[ids].sum()
                    loss.backward();optimizer.step()
                layer.eval();validation=evaluate(layer,cache['val']['x'],cache['val'][head],classes)
                history.append(dict(epoch=epoch,validation=validation))
                if validation['macroF1']>local_best:local_best=validation['macroF1'];local_epoch=epoch
                accepted_ok=validation['acceptedAccuracy'] is not None and validation['acceptedAccuracy']>=baseline['acceptedAccuracy']
                eligible=(validation['accuracy']>=baseline['accuracy'] and accepted_ok)
                if eligible and validation['macroF1']>best['macroF1']:
                    best=validation;best_state=copy.deepcopy(layer.state_dict());choice=dict(name=config['name'],epoch=epoch)
                write(output/'progress.json',dict(status='training-heads',head=head,candidate=config['name'],epoch=epoch,maximumEpochs=60,bestChoice=choice))
                if epoch-local_epoch>=12:break
            candidates.append(dict(configuration=config,history=history))
        selected[head]=best_state
        report['headResults'][head]=dict(baselineValidation=baseline,selectedValidation=best,choice=choice,candidates=candidates)
        print(json.dumps(dict(head=head,choice=choice,baselineAccuracy=baseline['accuracy'],selectedAccuracy=best['accuracy'],baselineMacroF1=baseline['macroF1'],selectedMacroF1=best['macroF1'])),flush=True)
    for head,state in selected.items():
        for name,value in state.items():payload['state_dict'][head+'_head.'+name]=value
    payload.update(version='resnet50-recovery-20261205',selectedOn='validation-macroF1',
        selectionProtocol=report['protocol'],trainingMode='frozen ImageNet backbone; independently selected and balanced linear heads')
    checkpoint=output/'resnet50-regions.pth';torch.save(payload,checkpoint)
    report['checkpointSha256']=sha(checkpoint)
    test=torch.load(original/'features-test.pt',map_location='cpu',weights_only=True)
    if test['datasetSha256']!=dataset_sha:raise ValueError('Test cache mismatch')
    report['test']={}
    for head,classes in (('object',OBJECTS),('material',MATERIALS)):
        layer=nn.Linear(2048,len(classes));layer.load_state_dict(selected[head])
        report['test'][head]=evaluate(layer,test['x'],test[head],classes)
    report['status']='complete';report['autoDeployed']=False
    write(output/'evaluation.json',report)
    write(output/'progress.json',dict(status='complete',checkpointSha256=report['checkpointSha256']))
    print(json.dumps(dict(status='complete',test={h:{k:r[k] for k in ('accuracy','macroF1','accepted','acceptedAccuracy')} for h,r in report['test'].items()})),flush=True)


if __name__=='__main__':main()
