"""Crop candidate labels using declared public metadata, without inventing truth.

Exports review records and thumbnails. Does not train or enable a material head.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import math
from pathlib import Path
import sys
from urllib.parse import urlparse
import requests
from PIL import Image,ImageOps,ImageDraw
import torch
from ultralytics import YOLO

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'outputs/classifier-recovery-20261205/public-label-review'
MATERIAL_MAP={'en:paper':'paper','en:plastic':'plastic','en:pp-5-polypropylene':'plastic'}


def download(item):
    code=item['code'];url=item.get('imageUrl')
    if not code or not code.isdigit() or not url:return None
    parsed=urlparse(url)
    if parsed.scheme!='https' or parsed.hostname not in {'images.openfoodfacts.org','static.openfoodfacts.org'}:return None
    target=OUTPUT/'images'/(code+'.jpg')
    try:
        if not target.exists():
            response=requests.get(url,headers={'User-Agent':'VisionSortAI-Research/1.0 (public packaging review)'},timeout=15,stream=True)
            response.raise_for_status();data=bytearray()
            for chunk in response.iter_content(65536):
                data.extend(chunk)
                if len(data)>4_000_000:raise ValueError('Public image too large')
            with Image.open(io.BytesIO(data)) as raw:
                image=ImageOps.exif_transpose(raw).convert('RGB')
                if image.width*image.height>12_000_000:raise ValueError('Image dimensions too large')
                image.save(target,quality=95)
        return item
    except (requests.RequestException,ValueError,OSError):return None


def main():
    torch.set_num_threads(4)
    (OUTPUT/'images').mkdir(parents=True,exist_ok=True);(OUTPUT/'crops').mkdir(exist_ok=True)
    summary=json.loads((OUTPUT.parent/'public-source-probe/summary.json').read_text(encoding='utf-8'))
    groups={}
    for item in summary['candidates']:
        if item['shape']=='en:label' and item['material'] in MATERIAL_MAP:
            groups.setdefault(item['code'],[]).append(item)
    selected=[items[0] for items in groups.values() if len({MATERIAL_MAP[i['material']] for i in items})==1]
    model=YOLO(str(ROOT/'trashsmart/models/yolo11s-regions.pt'))
    records=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for item in pool.map(download,selected):
            if item is None:continue
            image_path=OUTPUT/'images'/(item['code']+'.jpg')
            with Image.open(image_path) as original:image=original.convert('RGB')
            prediction=model(str(image_path),conf=.25,iou=.7,agnostic_nms=False,verbose=False)[0]
            boxes=prediction.boxes
            if boxes is None:continue
            for index,box in enumerate(boxes):
                if int(box.cls.item())!=3:continue
                x1,y1,x2,y2=box.xyxy[0].tolist()
                bbox=[max(0,int(x1)),max(0,int(y1)),min(image.width,math.ceil(x2)),min(image.height,math.ceil(y2))]
                if bbox[2]-bbox[0]<16 or bbox[3]-bbox[1]<16:continue
                crop=OUTPUT/'crops'/f'{item["code"]}-{index}.jpg';image.crop(tuple(bbox)).save(crop,quality=95)
                records.append(dict(id=crop.stem,groupId='off:'+item['code'],image=image_path.relative_to(OUTPUT).as_posix(),
                    crop=crop.relative_to(OUTPUT).as_posix(),bbox=bbox,partType='label',
                    source='Open Food Facts',sourceUrl='https://world.openfoodfacts.org/product/'+item['code'],
                    sourceImageUrl=item['imageUrl'],sourceMaterial=item['material'],proposedMaterial=MATERIAL_MAP[item['material']],
                    originalText=item['originalText'],imageSha256=hashlib.sha256(image_path.read_bytes()).hexdigest(),
                    detectionConfidence=float(box.conf.item()),geometryReviewed=False,materialVerified=False,
                    trainingEligible=False,license='Image: CC BY-SA; data: ODbL/DbCL; Open Food Facts contributors'))
    (OUTPUT/'review.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
    if records:
        cell_w,cell_h=220,210
        sheet=Image.new('RGB',(cell_w*4,cell_h*math.ceil(len(records)/4)),'white');draw=ImageDraw.Draw(sheet)
        for i,row in enumerate(records):
            x=(i%4)*cell_w;y=(i//4)*cell_h
            with Image.open(OUTPUT/row['crop']) as image:thumb=ImageOps.contain(image,(210,155))
            sheet.paste(thumb,(x+(cell_w-thumb.width)//2,y+2))
            draw.text((x+5,y+160),row['id'],fill='black')
            draw.text((x+5,y+177),'Source proposal: '+row['proposedMaterial'],fill='black')
            draw.text((x+5,y+193),'NOT VERIFIED',fill='red')
        sheet.save(OUTPUT/'review-contact-sheet.jpg',quality=90)
    result=dict(sourceProducts=len(selected),cropCandidates=len(records),verifiedMaterialCrops=0,trained=False)
    (OUTPUT/'summary.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
