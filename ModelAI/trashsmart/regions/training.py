"""Frozen ImageNet features, validation selection, and untouched test reporting."""
import copy
import json
import random
from collections import Counter
from pathlib import Path
import torch
from torch import nn
from PIL import Image
from torch.utils.data import Dataset, DataLoader
from trashsmart.shared.preprocessing import ResNetEvalTransform
from . import OBJECTS, MATERIALS, SCOPE
from .data import write, sha, verify
from .model import RegionResNet50


class Crops(Dataset):
    def __init__(self, root, rows):
        self.root,self.rows=Path(root),rows
        self.transform=ResNetEvalTransform()
    def __len__(self):return len(self.rows)
    def __getitem__(self,index):
        with Image.open(self.root/self.rows[index]['image']) as image:return self.transform(image)


def score(logits, targets, classes):
    valid=targets>=0
    matrix=torch.zeros(len(classes),len(classes),dtype=torch.int64)
    for a,p in zip(targets[valid].tolist(),logits[valid].argmax(1).tolist()):matrix[a,p]+=1
    support=matrix.sum(1);predicted=matrix.sum(0);tp=matrix.diag()
    denominator=support+predicted
    active=denominator>0
    f1=2*tp.float()/denominator.clamp_min(1)
    n=int(matrix.sum())
    return dict(samples=n,accuracy=float(tp.sum()/n) if n else None,
                macroF1=float(f1[active].mean()) if active.any() else None,classes=list(classes),
                support=support.tolist(),confusionMatrix=matrix.tolist())


def train_classifier(data, output, epochs=50, threads=4):
    root,output=Path(data),Path(output)
    manifest=verify(root)
    dataset_sha=sha(root/'manifest.json')
    if (output/'evaluation.json').is_file():
        existing=json.loads((output/'evaluation.json').read_text())
        if existing['datasetSha256']!=dataset_sha or existing['checkpointSha256']!=sha(output/'resnet50-regions.pth'):
            raise ValueError('Completed classifier does not match the frozen dataset/checkpoint')
        return existing
    torch.set_num_threads(threads);torch.manual_seed(42);random.seed(42)
    output.mkdir(parents=True,exist_ok=True)
    model=RegionResNet50(pretrained=True)
    model.backbone.eval()
    for p in model.backbone.parameters():p.requires_grad=False
    cache={};part_counts=Counter()
    for split in ('train','val','test'):
        rows=[r for r in manifest['cropRecords'] if r['split']==split]
        feature_path=output/f'features-{split}.pt'
        if feature_path.is_file():
            values=torch.load(feature_path,map_location='cpu',weights_only=True)
            if values.get('datasetSha256')!=dataset_sha or tuple(values['x'].shape)!=(len(rows),2048):
                raise ValueError('Feature cache does not match frozen data')
            cache[split]={**values,'rows':rows}
        else:
            features=[]
            loader=DataLoader(Crops(root,rows),batch_size=16,num_workers=0)
            with torch.inference_mode():
                for batch_index,images in enumerate(loader):
                    features.append(model.backbone(images).flatten(1).clone())
                    write(output/'progress.json',dict(status='extracting-features',split=split,batch=batch_index+1,batches=len(loader)))
            cache[split]=dict(x=torch.cat(features).clone(),object=torch.tensor([r['objectTarget'] for r in rows]),
                              material=torch.tensor([r['materialTarget'] for r in rows]),rows=rows,datasetSha256=dataset_sha)
            temporary=feature_path.with_suffix('.tmp')
            torch.save({k:v for k,v in cache[split].items() if k!='rows'},temporary);temporary.replace(feature_path)
        for r in rows:
            if split=='train' and r['materialTarget']>=0:
                region='cap' if r['objectTarget']==OBJECTS.index('cap') else r['region']
                part_counts[region]+=1
    def evaluate(split):
        model.eval()
        with torch.no_grad():logits=model.classify_features(cache[split]['x'])
        return {head:score(logits[head],cache[split][head],classes) for head,classes in (('object',OBJECTS),('material',MATERIALS))}
    optimizer=torch.optim.AdamW(list(model.object_head.parameters())+list(model.material_head.parameters()),lr=.001,weight_decay=.0001)
    best=-1.;best_state=None;history=[];best_epoch=0
    # Inference-mode feature tensors must become ordinary tensors for autograd.
    for values in cache.values():values['x']=values['x'].clone()
    train=cache['train'];n=len(train['x'])
    for epoch in range(epochs):
        model.object_head.train();model.material_head.train();losses=[]
        for ids in torch.randperm(n).split(64):
            optimizer.zero_grad();logits=model.classify_features(train['x'][ids]);loss=[]
            for head in ('object','material'):
                targets=train[head][ids];valid=targets>=0
                if valid.any():loss.append(nn.functional.cross_entropy(logits[head][valid],targets[valid]))
            if not loss:continue
            value=torch.stack(loss).mean();value.backward();optimizer.step();losses.append(float(value.detach()))
        validation=evaluate('val')
        current=sum(v['macroF1'] for v in validation.values())/2
        history.append(dict(epoch=epoch+1,loss=sum(losses)/len(losses),validation=validation))
        if current>best:
            best=current;best_epoch=epoch+1;best_state=copy.deepcopy(model.state_dict())
        write(output/'history.json',history)
        write(output/'progress.json',dict(status='training-heads',epoch=epoch+1,maximumEpochs=epochs,bestEpoch=best_epoch))
        if epoch+1-best_epoch>=10:break
    model.load_state_dict(best_state)
    payload=dict(architecture=model.architecture,scope=SCOPE,version=output.parent.name,
        objectClasses=list(OBJECTS),materialClasses=list(MATERIALS),state_dict=best_state,
        selectedOn='validation-macroF1',selectedEpoch=best_epoch,datasetSha256=sha(root/'manifest.json'),
        materialSupportedRegions=[k for k in ('object','cap','body','label') if part_counts[k]>0],
        materialTrainingSamplesByRegion=dict(part_counts),
        initialization='Official torchvision ResNet50 IMAGENET1K_V2',trainingMode='frozen ImageNet backbone and two trained heads',
        preprocessing='ResNetEvalTransform: enhancement + full-crop letterbox 224',labelMaterialAvailable=False)
    torch.save(payload,output/'resnet50-regions.pth')
    report=dict(status='complete',scope=SCOPE,checkpointSha256=sha(output/'resnet50-regions.pth'),
        datasetSha256=sha(root/'manifest.json'),selectedEpoch=best_epoch,validation=evaluate('val'),test=evaluate('test'),
        materialSupportedRegions=payload['materialSupportedRegions'],
        limitations='Ground-truth crops only. No detector errors included. Label material is unlabelled and unsupported. Geometry/classification is not physical material verification.')
    write(output/'evaluation.json',report);write(output/'progress.json',dict(status='complete',selectedEpoch=best_epoch))
    return report
