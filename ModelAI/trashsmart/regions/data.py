"""Prepare original-source geometry and masked crop labels without inventing materials."""
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from PIL import Image, ImageOps
from . import REGIONS, OBJECTS, MATERIALS, SCOPE


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path = Path(path)
    if path.name=='progress.json':
        from datetime import datetime, timezone
        value={**value,'updatedAt':datetime.now(timezone.utc).isoformat()}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def clipped(box, width, height):
    import math
    if len(box) != 4 or any(not math.isfinite(float(v)) for v in box):
        raise ValueError('Invalid bbox')
    x1, y1, x2, y2 = box
    result = [max(0, int(x1)), max(0, int(y1)), min(width, math.ceil(x2)), min(height, math.ceil(y2))]
    if result[0] >= result[2] or result[1] >= result[3]:
        raise ValueError('Empty bbox')
    return result


def from_coco(box, w, h):
    x, y, bw, bh = box
    return clipped([x, y, x+bw, y+bh], w, h)


def semantic(category):
    name, parent = category['name'].lower(), category.get('supercategory', '').lower()
    if parent == 'bottle': return 'bottle'
    if parent in ('bottle cap', 'lid'): return 'cap'
    if parent == 'can': return 'can'
    if parent == 'cup': return 'cup'
    if parent == 'carton': return 'carton'
    if parent in ('paper', 'cardboard'): return 'paper_item'
    if 'bag' in parent or 'wrapper' in parent: return 'bag'
    if 'container' in parent or 'jar' in parent: return 'container'
    return 'other'


def material(category):
    # Only explicit source material names. No inference from appearance or shape.
    name = category['name'].lower()
    if 'glass' in name: return 'glass'
    if name in ('drink can', 'food can', 'metal bottle cap', 'metal lid', 'aluminium foil', 'scrap metal', 'pop tab'): return 'metal'
    if name in ('normal paper', 'magazine paper', 'wrapping paper', 'tissues'): return 'paper'
    if name.startswith(('plastic ', 'clear plastic ', 'other plastic ')) or name in ('polypropylene bag', 'single-use carrier bag'): return 'plastic'
    return None


class Builder:
    def __init__(self, output):
        self.root = Path(output)
        if self.root.exists(): raise ValueError('Dataset exists; use a new snapshot directory')
        self.detector, self.crops, self.seen, self.groups = [], [], {}, {}
        self.counts = Counter()
        self.skipped = Counter()

    def image(self, image, split, group, source, name, boxes, classifier_boxes):
        if split not in ('train', 'val', 'test'): raise ValueError('Invalid split')
        image = image.convert('RGB')
        digest = hashlib.sha256(str(image.size).encode() + image.tobytes()).hexdigest()
        if digest in self.seen:
            if self.seen[digest] != split: raise ValueError('Decoded-pixel leakage across splits')
            self.skipped['duplicate-image'] += 1
            return
        if group in self.groups and self.groups[group] != split: raise ValueError('Group leakage')
        self.groups[group] = split
        self.seen[digest] = split
        w, h = image.size
        stem = source + '-' + digest[:20]
        if boxes is not None:
            image_path = self.root/'detector/images'/split/(stem+'.jpg')
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image.save(image_path, quality=95)
            lines=[]
            for kind, box in boxes:
                x1,y1,x2,y2=clipped(box,w,h)
                lines.append(f'{REGIONS.index(kind)} {(x1+x2)/2/w:.8f} {(y1+y2)/2/h:.8f} {(x2-x1)/w:.8f} {(y2-y1)/h:.8f}')
                self.counts[f'detector/{split}/{kind}'] += 1
            label_path=self.root/'detector/labels'/split/(stem+'.txt')
            label_path.parent.mkdir(parents=True,exist_ok=True)
            label_path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
            self.detector.append(dict(image=image_path.relative_to(self.root).as_posix(), imageSha256=sha(image_path),
                label=label_path.relative_to(self.root).as_posix(),labelSha256=sha(label_path),
                split=split,groupId=group,source=source,sourceImage=name,sourcePixelSha256=digest))
        for i, (box, kind, mat, region, basis) in enumerate(classifier_boxes):
            box=clipped(box,w,h)
            path=self.root/'crops'/split/f'{stem}-{i}.jpg'
            path.parent.mkdir(parents=True,exist_ok=True)
            image.crop(tuple(box)).save(path,quality=95)
            self.crops.append(dict(image=path.relative_to(self.root).as_posix(),imageSha256=sha(path),split=split,
                groupId=group,source=source,sourceImage=name,sourcePixelSha256=digest,bbox=box,region=region,
                objectTarget=OBJECTS.index(kind) if kind else -1,materialTarget=MATERIALS.index(mat) if mat else -1,
                materialBasis=basis if mat else 'not supplied by source'))
            if kind: self.counts[f'classifier/{split}/object/{kind}']+=1
            if mat: self.counts[f'classifier/{split}/material/{mat}']+=1

    def spin(self, public):
        public=Path(public)
        for split in ('train','val','test'):
            levels={level:json.loads((public/f'spin_metadata/spin_{split}_{level}.json').read_text())
                    for level in ('wholes','parts','subparts')}
            subcats={c['id']:str(c['name']) for c in levels['subparts']['categories']}
            bottle_ids={a['image_id'] for a in levels['subparts']['annotations'] if subcats[a['category_id']].startswith('Bottle-')}
            indexed={}
            for level, coco in levels.items():
                values=defaultdict(list)
                cats={c['id']:str(c['name']) for c in coco['categories']}
                for a in coco['annotations']:
                    if a['image_id'] in bottle_ids: values[a['image_id']].append((cats[a['category_id']],a))
                indexed[level]=values
            for info in levels['wholes']['images']:
                if info['id'] not in bottle_ids: continue
                matches=list((public/'images'/split).glob(Path(info['file_name']).stem+'.*'))
                if len(matches)!=1: raise ValueError('Missing or ambiguous original SPIN photo')
                with Image.open(matches[0]) as raw: image=ImageOps.exif_transpose(raw).convert('RGB')
                w,h=image.size
                if (w,h)!=(info['width'],info['height']): raise ValueError('SPIN coordinate/image size mismatch')
                boxes=[]; crops=[]
                # These five official ImageNet classes are the Bottle whole categories.
                bottle_wholes={52,58,70,87,153}
                for category,a in indexed['wholes'][info['id']]:
                    box=from_coco(a['bbox'],w,h); boxes.append(('object',box))
                    if a['category_id'] in bottle_wholes: crops.append((box,'bottle',None,'object',None))
                for category,a in indexed['parts'][info['id']]:
                    if category=='Bottle Body':
                        box=from_coco(a['bbox'],w,h); boxes.append(('body',box));crops.append((box,'body',None,'body',None))
                for category,a in indexed['subparts'][info['id']]:
                    kind={'Bottle-Mouth-Cap':'cap','Bottle-Body-Label':'label'}.get(category)
                    if kind:
                        box=from_coco(a['bbox'],w,h);boxes.append((kind,box));crops.append((box,kind,None,kind,None))
                self.image(image,split,'spin:'+info['file_name'],'spin',info['file_name'],boxes,crops)

    def taco(self, dataset, annotations):
        dataset=Path(dataset)
        source=json.loads((dataset/'source.json').read_text())
        coco=json.loads(Path(annotations).read_text())
        images={i['id']:i for i in coco['images']}
        cats={c['id']:c for c in source['categories']}
        anns={a['id']:a for a in coco['annotations']}
        for row in source['records']:
            info=images[row['source_id']]
            if info['file_name']!=row['source_filename']: raise ValueError('TACO source revision image mismatch')
            path=dataset/row['image']
            with Image.open(path) as raw: image=raw.convert('RGB')
            w,h=image.size
            normalized=(path.parent.parent/'labels'/(path.stem+'.txt')).read_text().splitlines()
            if len(normalized)!=len(row['annotation_ids']): raise ValueError('TACO box/annotation count mismatch')
            boxes=[]; crops=[]; has_bottle=False
            for line, aid in zip(normalized,row['annotation_ids']):
                ann=anns[aid]
                if ann['image_id']!=info['id']: raise ValueError('TACO annotation revision mismatch')
                category=cats[ann['category_id']]
                kind=semantic(category);mat=material(category)
                _,cx,cy,bw,bh=map(float,line.split())
                box=clipped([(cx-bw/2)*w,(cy-bh/2)*h,(cx+bw/2)*w,(cy+bh/2)*h],w,h)
                boxes.append(('object',box))
                crops.append((box,kind,mat,'object','Original TACO coarse category, not a chemical material measurement'))
                has_bottle |= kind=='bottle'
            # TACO has no attached body/label geometry. Such images must NOT teach
            # the detector that unlabelled attached parts are background.
            detector_boxes=None if has_bottle else boxes
            if has_bottle:self.skipped['taco-detector-missing-attached-part-labels']+=1
            self.image(image,'val' if row['split']=='valid' else row['split'],
                'taco:'+row['capture_group'],'taco',row['source_filename'],detector_boxes,crops)

    def finish(self, provenance):
        for split in ('train','val','test'):
            for kind in REGIONS:
                if not self.counts[f'detector/{split}/{kind}']: raise ValueError(f'Missing detector label: {split}/{kind}')
            for head,classes in (('object',OBJECTS),('material',MATERIALS)):
                if not any(self.counts[f'classifier/{split}/{head}/{k}'] for k in classes): raise ValueError('Missing classifier split')
        config=dict(path=str((self.root/'detector').resolve()),train='images/train',val='images/val',test='images/test',names=list(REGIONS))
        write(self.root/'detector/data.yaml',config)
        report=dict(schemaVersion=1,scope=SCOPE,regionClasses=list(REGIONS),objectClasses=list(OBJECTS),materialClasses=list(MATERIALS),
            counts=dict(self.counts),excluded=dict(self.skipped),detectorRecords=self.detector,cropRecords=self.crops,sources=provenance,
            materialLimitations='SPIN provides geometry only. Label material has no ground truth here. TACO materials are source category labels, not polymer verification.',
            splitPolicy='Original SPIN split and existing TACO capture-group split retained. Cross-source decoded-pixel overlap is rejected. Product identity not available for SPIN.',
            validatedForDeployment=False)
        write(self.root/'manifest.json',report)
        return report

    def trashnet(self, root):
        root=Path(root)
        photos=root/'data/dataset-resized'
        if (photos/'dataset-resized').is_dir():photos=photos/'dataset-resized'
        candidates=[];digests=defaultdict(list)
        for split in ('train','val','test'):
            listing=root/'data'/f'one-indexed-files-notrash_{split}.txt'
            for line in listing.read_text().splitlines():
                name,index=line.split()
                import re
                kind=re.fullmatch(r'(glass|paper|cardboard|plastic|metal|trash)[0-9]+\.jpg',name)
                if not kind:raise ValueError('Unexpected TrashNet filename')
                mat=kind[1]
                if mat not in MATERIALS:continue
                path=photos/mat/name
                with Image.open(path) as raw:image=raw.convert('RGB')
                digest=hashlib.sha256(str(image.size).encode()+image.tobytes()).hexdigest()
                entry=(split,name,mat,path,digest)
                candidates.append(entry);digests[digest].append(entry)
        for split,name,mat,path,digest in candidates:
            # Quarantine every member of duplicate sets, rather than moving a
            # duplicate test photo into training or retaining its training twin.
            if len(digests[digest])>1 or digest in self.seen:
                self.skipped['trashnet-duplicate-quarantined']+=1
                continue
            with Image.open(path) as raw:image=raw.convert('RGB')
            w,h=image.size
            self.image(image,split,'trashnet:'+name,'trashnet',name,None,
                [([0,0,w,h],None,mat,'object','Original TrashNet material category; whole isolated object image')])


def prepare(public, taco, annotations, output, trashnet=None):
    expected=json.loads((Path(taco)/'source.json').read_text())['annotations_sha256']
    if sha(annotations)!=expected:raise ValueError('Exact original TACO annotation revision required')
    b=Builder(output)
    b.spin(public)
    b.taco(taco,annotations)
    sources=[
        dict(name='SPIN / PartImageNet',url='https://github.com/joshmyersdean/spin-api',
             datasheet='https://raw.githubusercontent.com/joshmyersdean/spin-api/main/data_spec/datasheet.md',
             annotationsLicense='CC BY 4.0',imageTerms='Original ImageNet / PartImageNet image terms also apply',
             metadataSha256={p.name:sha(p) for p in (Path(public)/'spin_metadata').glob('*.json')}),
        dict(name='TACO',url='https://github.com/pedropro/TACO',doi='10.5281/zenodo.3354286',
             annotationsSha256=sha(annotations),preparedSourceSha256=sha(Path(taco)/'source.json'),
             licenseNote='Original research dataset. Source metadata lacks per-image licenses. Do not claim every photo is CC BY or redistribute photos as an independently licensed collection.')]
    if trashnet is not None:
        b.trashnet(trashnet)
        sources.append(dict(name='TrashNet',url='https://github.com/garythung/trashnet',license='MIT',
            splitFilesSha256={s:sha(Path(trashnet)/'data'/f'one-indexed-files-notrash_{s}.txt') for s in ('train','val','test')},
            use='Material classification only. No fabricated boxes or cap/label material labels. Cardboard excluded from the four-material task.'))
    return b.finish(sources)


def verify(root):
    root=Path(root).resolve()
    report=json.loads((root/'manifest.json').read_text())
    if report['scope']!=SCOPE or report['regionClasses']!=list(REGIONS):raise ValueError('Wrong dataset scope')
    groups={}
    for row in report['detectorRecords']+report['cropRecords']:
        if row['groupId'] in groups and groups[row['groupId']]!=row['split']:raise ValueError('Group leakage')
        groups[row['groupId']]=row['split']
        for key in ('image','label'):
            if key not in row:continue
            path=(root/row[key]).resolve()
            if not path.is_relative_to(root) or sha(path)!=row[key+'Sha256']:raise ValueError('Frozen dataset changed')
    return report


def extend_material_source(data, output, trashnet):
    """Create a new immutable snapshot by adding author-labelled isolated objects."""
    import shutil
    report=verify(data)
    b=Builder(output)
    shutil.copytree(data,output,ignore=shutil.ignore_patterns('manifest.json','data.yaml'))
    b.detector=report['detectorRecords'];b.crops=report['cropRecords']
    b.counts=Counter(report['counts']);b.skipped=Counter(report['excluded'])
    for r in b.detector+b.crops:
        b.seen[r['sourcePixelSha256']]=r['split'];b.groups[r['groupId']]=r['split']
    b.trashnet(trashnet)
    source=dict(name='TrashNet',url='https://github.com/garythung/trashnet',license='MIT',
        use='Original material labels and original train/val/test lists. No inferred object identities or part labels.',
        splitFilesSha256={s:sha(Path(trashnet)/'data'/f'one-indexed-files-notrash_{s}.txt') for s in ('train','val','test')})
    return b.finish(report['sources']+[source])
