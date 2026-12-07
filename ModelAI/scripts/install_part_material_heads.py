"""Install validated part heads, keeping original model weights and old flow intact."""
import argparse
import copy
import json
import os
from pathlib import Path
import sys
import torch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from trashsmart.regions.data import sha,write
from trashsmart.regions.model import load_model


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--experiments',nargs='+',required=True)
    args=parser.parse_args()
    parent=ROOT/'outputs/classifier-recovery-20261205'
    models=ROOT/'trashsmart/models';base=models/'resnet50-regions.pth'
    payload=torch.load(base,map_location='cpu',weights_only=True)
    baseline_state=dict(payload['state_dict'])
    base_sha=sha(base);selected={};evidence={}
    for name in args.experiments:
        folder=parent/name
        if folder.parent.resolve()!=parent.resolve():raise ValueError('Invalid experiment path')
        report=json.loads((folder/'evaluation.json').read_text(encoding='utf-8'))
        if report['status']!='complete' or report['baseCheckpointSha256']!=base_sha:
            raise ValueError('Incomplete or incompatible experiment')
        if not report.get('deploymentEligible'):continue
        candidate=folder/'resnet50-regions-parts.pth'
        if sha(candidate)!=report['checkpointSha256']:raise ValueError('Candidate checksum mismatch')
        source=torch.load(candidate,map_location='cpu',weights_only=True)
        for key,value in baseline_state.items():
            if not torch.equal(source['state_dict'][key],value):
                raise ValueError('Part head release must preserve original backbone and general heads')
        for region,spec in source['partMaterialHeads'].items():
            result=report['heads'][region]
            if result['status']!='validated' or spec['validated'] is not True:
                raise ValueError('Unvalidated part head')
            if region in selected:raise ValueError('Select one evaluated head per part')
            selected[region]=copy.deepcopy(spec)
            for key,value in source['state_dict'].items():
                if key.startswith('part_material_heads.'+region+'.'):payload['state_dict'][key]=value
            evidence[region]=dict(experiment=name,datasetSha256=report['datasetSha256'],
                validation=result['validation'],test=result['test'],operating=result['testOperating'])
    if not selected:raise ValueError('No eligible part heads to install')
    payload['partMaterialHeads']=selected
    payload['materialSupportedRegions']=sorted(set(payload['materialSupportedRegions'])|set(selected))
    payload['labelMaterialAvailable']='label' in selected
    payload['version']='resnet50-parts-20261205-'+'-'.join(sorted(selected))
    filename=payload['version']+'.pth';target=models/filename
    temporary=target.with_suffix('.pth.installing')
    torch.save(payload,temporary)
    load_model(temporary,'cpu')
    if target.exists():
        existing=torch.load(target,map_location='cpu',weights_only=True)
        if existing['partMaterialHeads']!=selected or any(not torch.equal(existing['state_dict'][k],v) for k,v in payload['state_dict'].items()):
            raise ValueError('Existing release differs; choose a new release name')
        temporary.unlink()
    else:os.replace(temporary,target)
    release=dict(file=filename,sha256=sha(target),baseCheckpointSha256=base_sha,
        version=payload['version'],parts=evidence,sourcePhysicalVerificationByThisProject=False)
    pointer=models/'region-classifier-active.json';staged=pointer.with_suffix('.json.installing')
    write(staged,release);os.replace(staged,pointer)
    write(parent/'installed-part-release.json',release)
    print(json.dumps(release),flush=True)


if __name__=='__main__':main()
