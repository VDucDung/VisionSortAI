"""Freeze expanded training data with the original held-out regression benchmark.

This benchmark has already been evaluated. It is never described as a new blind
test, and no sample or GTIN prefix from it is admitted to training/validation.
"""
import copy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from trashsmart.regions.data import sha,write


def main():
    parent=ROOT/'outputs/classifier-recovery-20261205'
    output=parent/'expanded-label-benchmark';target=output/'manifest.json'
    if target.exists():raise ValueError('Frozen benchmark already exists')
    original=parent/'weighted-part-dataset';expanded=parent/'weighted-part-expanded'
    a=json.loads((original/'manifest.json').read_text(encoding='utf-8'))
    b=json.loads((expanded/'manifest.json').read_text(encoding='utf-8'))
    records=[]
    for dataset,manifest in ((expanded,b),(original,a)):
        for row in manifest['records']:
            if row['region']!='label':continue
            if (dataset==expanded and row['split']=='test') or (dataset==original and row['split']!='test'):continue
            item=copy.deepcopy(row)
            for field in ('image','sourceImage'):item[field]='../'+dataset.name+'/'+row[field]
            records.append(item)
    for key in ('groupId','sourcePixelSha256','imageSha256'):
        partitions={split:{r[key] for r in records if r['split']==split} for split in ('train','val','test')}
        for left,right in (('train','val'),('train','test'),('val','test')):
            if partitions[left]&partitions[right]:raise ValueError('Cross-split leakage: '+key)
    manifest=dict(schemaVersion=1,source=b['source'],license=b['license'],records=records,
        sourceAnnotationsAreNotIndependentPhysicalVerification=True,
        sourceCsvSha256=b['sourceCsvSha256'],detectorSha256=b['detectorSha256'],
        splitPolicy='Original prefix-group test held out of expanded train/validation. Previously evaluated regression benchmark, not a new blind test.',
        benchmarkPreviouslyEvaluated=True,sourceManifestSha256=[sha(original/'manifest.json'),sha(expanded/'manifest.json')])
    write(target,manifest)
    print(json.dumps(dict(records=len(records),splits={s:sum(r['split']==s for r in records) for s in ('train','val','test')})))


if __name__=='__main__':main()
