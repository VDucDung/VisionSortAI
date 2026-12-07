"""Build source-labelled label/cap crops from the OFF measured-component export.

Only unambiguous, positively weighted components of bottles/vials/jars are used.
Source photographs come from the official public S3 image archive. No images or
labels are synthesized; detection proposes geometry, never material targets.
"""
import argparse
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import random
import sys
import time
import requests
from PIL import Image,ImageOps
import torch
from ultralytics import YOLO

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from trashsmart.regions.data import write,sha

BODY_SHAPES={'en:bottle','en:bottle-or-vial','en:jar','en:squeeze-bottle'}
PART_SHAPES={'en:label':'label','en:bottle-cap':'cap','en:cap':'cap','en:lid':'cap'}


def positive(value):
    try:return math.isfinite(float(value)) and float(value)>0
    except (TypeError,ValueError):return False


def material(row):
    exact=row.get('material','');parent=row.get('parent_material','')
    if exact in {'en:paper','en:other-paper','en:coated-paper','en:uncoated-paper'}:return 'paper'
    if parent=='en:plastic':return 'plastic'
    if parent=='en:metal':return 'metal'
    return None


def split_for(code):
    # A conservative GTIN prefix proxy keeps nearby product variants together.
    # It is not asserted to be an exact brand identifier.
    family=code.zfill(13)[:7]
    value=int(hashlib.sha256(('weighted-parts-v1:'+family).encode()).hexdigest()[:8],16)%100
    return family,'train' if value<70 else 'val' if value<85 else 'test'


def fetch(job):
    code,out,cache=job
    normalized=code.zfill(13)
    url='https://openfoodfacts-images.s3.eu-west-3.amazonaws.com/data/'+'/'.join((normalized[:3],normalized[3:6],normalized[6:9],normalized[9:]))+'/1.400.jpg'
    target=out/'images'/(code+'.jpg')
    try:
        if not target.exists() and cache and (cache/'images'/(code+'.jpg')).exists():
            import shutil
            shutil.copyfile(cache/'images'/(code+'.jpg'),target)
        if not target.exists():
            with requests.get(url,timeout=12,stream=True) as response:
                response.raise_for_status();buffer=bytearray()
                for chunk in response.iter_content(65536):
                    buffer.extend(chunk)
                    if len(buffer)>2_000_000:raise ValueError('Oversized image')
            with Image.open(io.BytesIO(buffer)) as raw:
                image=ImageOps.exif_transpose(raw).convert('RGB')
                if image.width*image.height>12_000_000:raise ValueError('Oversized image')
                image.save(target,quality=95)
        return code,target,url
    except (requests.RequestException,ValueError,OSError):return code,None,url


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--maximum-products',type=int,default=800)
    parser.add_argument('--output-name',default='weighted-part-dataset')
    parser.add_argument('--previous-dataset',type=Path)
    args=parser.parse_args()
    torch.set_num_threads(4);random.seed(42)
    parent=ROOT/'outputs/classifier-recovery-20261205';out=parent/args.output_name
    if out.parent.resolve()!=parent.resolve():raise ValueError('Output must be a direct experiment child')
    previous_groups=set()
    if args.previous_dataset:
        previous=json.loads((args.previous_dataset/'manifest.json').read_text(encoding='utf-8'))
        previous_groups={r['groupId'] for r in previous['records']}
    (out/'images').mkdir(parents=True,exist_ok=True);(out/'crops').mkdir(exist_ok=True)
    if (out/'manifest.json').exists():raise ValueError('Completed dataset exists; never overwrite frozen splits')
    original=parent/'weighted-source/components.tsv'
    rows=list(csv.DictReader(io.StringIO(original.read_text(encoding='utf-8-sig')),delimiter='\t'))
    bottles={r['code'] for r in rows if r['shape'] in BODY_SHAPES}
    grouped=defaultdict(lambda:defaultdict(list))
    for row in rows:
        code=row['code'];kind=PART_SHAPES.get(row['shape'])
        if code not in bottles or not kind or not code.isdigit():continue
        grouped[code][kind].append(row)
    targets={}
    for code,parts in grouped.items():
        item={}
        for kind,records in parts.items():
            allowed={'paper','plastic'} if kind=='label' else {'metal','plastic'}
            labels={material(r) for r in records}
            if len(labels)!=1 or not labels<=allowed:continue
            measured=[r for r in records if positive(r.get('weight_measured')) or positive(r.get('weight_specified'))]
            if measured:item[kind]=dict(material=next(iter(labels)),evidence=measured)
        if item:targets[code]=item
    # Interleave minority material groups before applying the bounded download.
    buckets=defaultdict(list)
    for code,parts in targets.items():
        key=tuple(sorted((k,v['material']) for k,v in parts.items()));buckets[key].append(code)
    for values in buckets.values():random.shuffle(values)
    codes=[]
    while buckets and len(codes)<args.maximum_products:
        for key in list(buckets):
            codes.append(buckets[key].pop())
            if not buckets[key]:del buckets[key]
            if len(codes)>=args.maximum_products:break
    model_path=ROOT/'trashsmart/models/yolo11s-regions.pt';detector=YOLO(str(model_path))
    candidates=[];counts=Counter();seen_images={};seen_crops=set();conflicts=set();started=time.monotonic()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for processed,(code,path,url) in enumerate(pool.map(fetch,((c,out,args.previous_dataset) for c in codes)),1):
            if path is None:counts['image-unavailable']+=1
            else:
                with Image.open(path) as raw:image=raw.convert('RGB')
                digest=hashlib.sha256(str(image.size).encode()+image.tobytes()).hexdigest()
                family,split=split_for(code)
                if digest in seen_images:
                    counts['duplicate-image']+=1
                    if seen_images[digest]!=split:conflicts.add(digest)
                else:
                    seen_images[digest]=split
                    prediction=detector(str(path),conf=.4,iou=.7,agnostic_nms=False,verbose=False)[0]
                    boxes=prediction.boxes
                    if boxes is not None:
                        parents=[b.xyxy[0].tolist() for b in boxes if int(b.cls.item()) in (0,1)]
                        for index,box in enumerate(boxes):
                            kind={2:'cap',3:'label'}.get(int(box.cls.item()))
                            if kind not in targets[code]:continue
                            x1,y1,x2,y2=box.xyxy[0].tolist();area=(x2-x1)*(y2-y1)
                            if min(x2-x1,y2-y1)<12:continue
                            compatible=[]
                            for p in parents:
                                intersection=max(0,min(x2,p[2])-max(x1,p[0]))*max(0,min(y2,p[3])-max(y1,p[1]))
                                if intersection/area>=.95 and area/((p[2]-p[0])*(p[3]-p[1]))<.9:compatible.append(p)
                            if not compatible:counts['unmatched-part']+=1;continue
                            bbox=[max(0,int(x1)),max(0,int(y1)),min(image.width,math.ceil(x2)),min(image.height,math.ceil(y2))]
                            crop=image.crop(tuple(bbox));crop_digest=hashlib.sha256(str(crop.size).encode()+crop.tobytes()).hexdigest()
                            if crop_digest in seen_crops:counts['duplicate-crop']+=1;continue
                            seen_crops.add(crop_digest);crop_path=out/'crops'/f'{code}-{kind}-{index}.jpg';crop.save(crop_path,quality=95)
                            target=targets[code][kind]
                            candidates.append(dict(image=crop_path.relative_to(out).as_posix(),imageSha256=sha(crop_path),
                                sourceImage=path.relative_to(out).as_posix(),sourcePixelSha256=digest,groupId=family,
                                productCode=code,split=split,region=kind,material=target['material'],bbox=bbox,
                                materialBasis='OFF_DECLARED_COMPONENT_WITH_REPORTED_WEIGHT',evidence=target['evidence'],
                                sourceUrl='https://world.openfoodfacts.org/product/'+code,sourceImageUrl=url,
                                detectionConfidence=float(box.conf.item()),physicalVerificationByThisProject=False))
                            counts[f'{split}/{kind}/{target["material"]}']+=1
            if processed%10==0 or processed==len(codes):
                write(out/'progress.json',dict(status='building',processed=processed,products=len(codes),crops=len(candidates),counts=dict(counts),elapsedSeconds=round(time.monotonic()-started)))
                print(json.dumps(dict(processed=processed,products=len(codes),crops=len(candidates))),flush=True)
    candidates=[r for r in candidates if r['sourcePixelSha256'] not in conflicts
                and not (r['split']=='test' and r['groupId'] in previous_groups)]
    final=Counter(f'{r["split"]}/{r["region"]}/{r["material"]}' for r in candidates)
    manifest=dict(schemaVersion=1,source='Open Food Facts component-weight export and official S3 photographs',
        sourceCsvSha256=sha(original),detectorSha256=sha(model_path),
        splitPolicy='GTIN prefix proxy groups, immutable deterministic split, cross-split duplicate photographs quarantined',
        license='Metadata ODbL/DbCL. Photographs CC BY-SA, Open Food Facts contributors; source URLs in each record.',
        sourceAnnotationsAreNotIndependentPhysicalVerification=True,counts=dict(final),records=candidates)
    if args.previous_dataset:
        manifest['splitPolicy']+='; all previously observed test prefix groups excluded from new test'
        manifest['previousDatasetSha256']=sha(args.previous_dataset/'manifest.json')
        manifest['previousGroupsExcludedFromTest']=sorted(previous_groups)
    write(out/'manifest.json',manifest);write(out/'progress.json',dict(status='complete',products=len(codes),crops=len(candidates),counts=dict(final)))
    print(json.dumps(dict(status='complete',crops=len(candidates),counts=dict(final))),flush=True)


if __name__=='__main__':main()
