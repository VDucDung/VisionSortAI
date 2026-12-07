"""One scene detection call, one crop-classification batch, explicit parent association."""
import math
import numpy as np
import torch
from trashsmart.attributes import HEADS, unknown
from trashsmart.shared.preprocessing import preprocess_resnet_crop
from . import REGIONS, OBJECTS, MATERIALS

NAMES={'bottle':'Chai','can':'Lon','cup':'Cốc','container':'Hộp chứa','bag':'Túi hoặc bao bì',
       'paper_item':'Giấy','carton':'Hộp bìa','cap':'Nắp','body':'Thân chai','label':'Nhãn dán','other':'Vật thể khác','unknown':'Vật thể chưa rõ'}
MAT_NAMES={'glass':'thủy tinh','metal':'kim loại','paper':'giấy','plastic':'nhựa','unknown':'chưa rõ vật liệu'}


def intersection_fraction(part,parent):
    x1,y1,x2,y2=part;px1,py1,px2,py2=parent
    intersection=max(0,min(x2,px2)-max(x1,px1))*max(0,min(y2,py2)-max(y1,py1))
    return intersection/((x2-x1)*(y2-y1))


def associate(regions):
    parents=[r for r in regions if r['region']=='object']
    parts=[r for r in regions if r['region']!='object']
    for parent in parents:parent['parts']=[]
    for part in parts:
        candidates=[p for p in parents if p['region']=='object' and p['objectLabel'] in ('bottle','unknown') and intersection_fraction(part['bbox'],p['bbox'])>=.95]
        # Never pick arbitrarily between overlapping bottles.
        if len(candidates)==1:
            candidates[0]['parts'].append(part)
        else:
            part['parts']=[]
            part['associationUncertain']=bool(candidates)
            parents.append(part)
    return parents


def classify_regions(image, detector, classifier, conf, iou, image_size, threshold, lock):
    h,w=image.shape[:2]
    with lock:
        predictions=detector(image,imgsz=image_size,conf=conf,iou=iou,agnostic_nms=False,augment=False)
    regions=[];crops=[]
    for result in predictions:
        if result.boxes is None:continue
        for box in result.boxes:
            score=float(box.conf.item());kind=REGIONS[int(box.cls.item())]
            coords=box.xyxy[0].tolist()
            if not math.isfinite(score) or not all(math.isfinite(v) for v in coords):continue
            x1,y1,x2,y2=coords
            coords=[max(0,int(x1)),max(0,int(y1)),min(w,math.ceil(x2)),min(h,math.ceil(y2))]
            if coords[0]>=coords[2] or coords[1]>=coords[3] or score<conf:continue
            regions.append(dict(region=kind,bbox=coords,detectorConfidence=score))
            crops.append(preprocess_resnet_crop(image[coords[1]:coords[3],coords[0]:coords[2]]))
    if not crops:return []
    device=next(classifier.parameters()).device
    with lock,torch.inference_mode():
        logits=classifier(torch.stack(crops).to(device))
        probabilities={k:v.softmax(1).cpu() for k,v in logits.items()}
    for i,row in enumerate(regions):
        for head,classes,key in (('object',OBJECTS,'objectLabel'),('material',MATERIALS,'material')):
            active_head=head;active_threshold=threshold
            if head=='material' and row['region']+'_material' in probabilities:
                active_head=row['region']+'_material'
                classes=classifier.part_material_classes[row['region']]
                active_threshold=classifier.part_material_thresholds[row['region']]
            score,index=probabilities[active_head][i].max(0)
            row[key]=classes[int(index)] if float(score)>=active_threshold else 'unknown'
            row[head+'Confidence']=round(float(score),5)
        row['objectSource']='ResNet50'
        if row['region']!='object':
            # YOLO has already classified the part. A second classifier must
            # not turn a localized label/cap/body back into an unknown object.
            row['classifierObjectLabel']=row['objectLabel']
            row['classifierObjectConfidence']=row['objectConfidence']
            row['objectLabel']=row['region']
            row['objectConfidence']=row['detectorConfidence']
            row['objectSource']='YOLO11s'
        # Support comes from the selected checkpoint's training and evaluation.
        # High softmax confidence alone does not establish support for a crop.
        if row['region'] not in classifier.material_supported_regions:
            row['material']='unknown'
            row['materialUnsupported']=True
            row['materialUnknownReason']='UNSUPPORTED_REGION'
        elif row['material']=='unknown':
            row['materialUnknownReason']='LOW_CONFIDENCE'
        else:
            row['materialUnknownReason']=None
    return associate(regions)


def attribute(value, confidence):
    return dict(value=value,confidence=confidence,status='KNOWN',source='MODEL',verified=False)


def response(image,detector,classifier,*,conf,iou,image_size,threshold,lock,request_id=None,original_url=None):
    from trashsmart.pipeline.storage import upload_image_bytes_to_cloudinary,upload_crop_to_cloudinary
    from trashsmart.pipeline.utils import draw_label_box
    import cv2
    parents=classify_regions(image,detector,classifier,conf,iou,image_size,threshold,lock)
    annotated=image.copy();detections=[]
    for parent in parents:
        bbox=parent['bbox'];kind=parent['objectLabel'];bottle=parent['region']=='object' and kind=='bottle'
        mismatch=parent['region']!='object' and kind not in (parent['region'],'unknown')
        attributes={k:unknown() for k in HEADS}
        material=parent['material'];material_conf=parent['materialConfidence']
        components=[]
        if material!='unknown':attributes['bodyMaterial']=attribute(material,material_conf)
        selected_parts=sorted(parent['parts'],key=lambda p:p['detectorConfidence'],reverse=True)[:30]
        for part in selected_parts:
            ptype=part['region'];coords=part['bbox']
            # The whole-bottle material target represents the body. Keep its
            # provenance explicit; do not pretend the body crop has its own model.
            part_material=part['material'];part_confidence=part['materialConfidence']
            part_source='REGION_CLASSIFIER'
            part_reason=part.get('materialUnknownReason')
            if bottle and ptype=='body' and part_material=='unknown' and material!='unknown':
                part_material=material;part_confidence=material_conf
                part_source='WHOLE_OBJECT';part_reason=None
            # Clipping is safe only after a unique geometric parent is identified.
            coords=[max(bbox[0],coords[0]),max(bbox[1],coords[1]),min(bbox[2],coords[2]),min(bbox[3],coords[3])]
            components.append(dict(partType=ptype,material=part_material,detectionConfidence=part['detectorConfidence'],
                materialConfidence=part_confidence,materialSource=part_source,materialUnknownReason=part_reason,
                needsConfirm=part_material=='unknown',
                **dict(zip(('x1','y1','x2','y2'),coords))))
            if bottle:
                if ptype in ('cap','label'):
                    attributes[ptype+'Presence']=attribute('present',part['detectorConfidence'])
            cv2.rectangle(annotated,tuple(coords[:2]),tuple(coords[2:]),(220,160,30),1)
            draw_label_box(annotated,NAMES[ptype]+' · '+MAT_NAMES[part_material],coords[0],coords[1],font_size=15)
        if bottle:
            for ptype in ('body','cap','label'):
                matching=[p for p in selected_parts if p['region']==ptype]
                values={p['material'] for p in matching}
                if len(values)==1 and 'unknown' not in values:
                    attributes[ptype+'Material']=attribute(next(iter(values)),min(p['materialConfidence'] for p in matching))
                elif matching and ptype!='body':attributes[ptype+'Material']=unknown()
        # Missing boxes mean unobserved, never automatic absence.
        status='BOTTLE' if bottle else 'NEEDS_CONFIRM' if kind=='unknown' or mismatch else 'NOT_BOTTLE'
        if not bottle:
            for key in HEADS:
                if key!='bodyMaterial':attributes[key]=unknown()
        needs=(mismatch or len(parent['parts'])>30 or kind=='unknown' or material=='unknown' or parent.get('associationUncertain',False)
               or any(c['needsConfirm'] for c in components)
               or bottle and any(a['status']=='UNKNOWN' for a in attributes.values()))
        title=NAMES[kind]+' · '+MAT_NAMES[material]
        cv2.rectangle(annotated,tuple(bbox[:2]),tuple(bbox[2:]),(0,180,70),2)
        draw_label_box(annotated,title,bbox[0],max(0,bbox[1]-25),font_size=18)
        detections.append(dict(label=material,labelDisplay=title,objectLabel=kind,objectConfidence=parent['objectConfidence'],regionType=parent['region'],
            objectSource=parent['objectSource'],
            confidence=material_conf,detectorConfidence=parent['detectorConfidence'],objectStatus=status,needsConfirm=bool(needs),
            materialUnknownReason=parent.get('materialUnknownReason'),
            attributes=attributes,attributeModelVersion=classifier.model_version,componentAnalysisStatus='COMPLETED',
            components=components,**dict(zip(('x1','y1','x2','y2'),bbox))))
    ok,encoded=cv2.imencode('.jpg',annotated,[int(cv2.IMWRITE_JPEG_QUALITY),92])
    if not ok:raise RuntimeError('Cannot encode region annotations')
    annotated_url=upload_image_bytes_to_cloudinary(encoded.tobytes(),folder='hauitrash/annotated',
        public_id=f'req_{request_id}' if request_id else None,overwrite=bool(request_id))
    for detection in detections:detection['annotatedUrl']=annotated_url
    return dict(apiVersion='1',analysisMode='object_part_cascade',attributeSchemaVersion=1,componentsApiVersion=1,
        componentModelVersion=classifier.model_version,modelVersions=dict(detector='YOLO11s',classifier='ResNet50'),
        requestId=request_id,imageUrl=original_url,annotatedUrl=annotated_url,count=len(detections),imageWidth=image.shape[1],imageHeight=image.shape[0],
        componentCount=sum(len(d['components']) for d in detections),
        confidenceAvg=sum(d['confidence'] for d in detections)/len(detections) if detections else 0.,
        requiresConfirmation=any(d['needsConfirm'] for d in detections),detections=detections)
