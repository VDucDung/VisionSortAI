"""Scene-to-parts association, independent crop classification and unknown handling."""
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import numpy as np
import torch
from torch import nn
from PIL import Image
from trashsmart.regions import OBJECTS, MATERIALS, REGIONS
from trashsmart.regions.data import Builder, semantic, material
from trashsmart.regions.inference import associate, classify_regions, response
from trashsmart.regions.training import score


class Classifier(nn.Module):
    def __init__(self):
        super().__init__();self.weight=nn.Parameter(torch.zeros(1));self.calls=0
        self.material_supported_regions=('object','cap');self.model_version='fixture'
    def forward(self,images):
        self.calls+=1
        kinds=['bottle','body','cap','label'][:len(images)]
        objects=torch.full((len(images),len(OBJECTS)),-20.)
        materials=torch.full((len(images),len(MATERIALS)),-20.)
        for i,k in enumerate(kinds):objects[i,OBJECTS.index(k)]=20.
        materials[:,MATERIALS.index('plastic')]=20.
        return dict(object=objects,material=materials)


def detector():
    boxes=[SimpleNamespace(cls=torch.tensor(i),conf=torch.tensor(.95),xyxy=torch.tensor([box],dtype=torch.float))
        for i,box in enumerate(([10,10,190,190],[15,40,185,185],[80,15,110,35],[40,80,160,130]))]
    return Mock(return_value=[SimpleNamespace(boxes=boxes)])


class CascadeTests(unittest.TestCase):
    def test_part_head_uses_its_validated_threshold_instead_of_global_threshold(self):
        class WithLabelHead(Classifier):
            def __init__(self):
                super().__init__();self.material_supported_regions=('object','cap','label')
                self.part_material_classes={'label':('paper','plastic')};self.part_material_thresholds={'label':.9}
            def forward(self,images):
                result=super().forward(images)
                result['label_material']=torch.tensor([[1.,0.]]).repeat(len(images),1)
                return result
        rows=classify_regions(np.zeros((200,200,3),np.uint8),detector(),WithLabelHead(),.25,.6,640,.5,threading.Lock())
        label=rows[0]['parts'][2]
        self.assertEqual(label['material'],'unknown')
        self.assertEqual(label['materialUnknownReason'],'LOW_CONFIDENCE')

    def test_validated_label_head_classifies_label_material_in_the_same_resnet_batch(self):
        class WithLabelHead(Classifier):
            def __init__(self):
                super().__init__();self.material_supported_regions=('object','cap','label')
                self.part_material_classes={'label':('paper','plastic')};self.part_material_thresholds={'label':.7}
            def forward(self,images):
                result=super().forward(images)
                result['label_material']=torch.tensor([[20.,-20.]]).repeat(len(images),1)
                return result
        classifier=WithLabelHead()
        rows=classify_regions(np.zeros((200,200,3),np.uint8),detector(),classifier,.25,.6,640,.7,threading.Lock())
        self.assertEqual(classifier.calls,1)
        self.assertEqual(rows[0]['parts'][2]['material'],'paper')
        self.assertIsNone(rows[0]['parts'][2]['materialUnknownReason'])
        self.assertEqual(rows[0]['parts'][1]['material'],'plastic')
    def test_detected_part_identity_is_not_overridden_by_the_semantic_resnet_head(self):
        d=detector();d.return_value[0].boxes=d.return_value[0].boxes[3:]
        with patch('trashsmart.pipeline.storage.upload_image_bytes_to_cloudinary',return_value=None):
            result=response(np.zeros((200,200,3),np.uint8),d,Classifier(),conf=.25,iou=.6,
                image_size=640,threshold=.7,lock=threading.Lock())
        item=result['detections'][0]
        self.assertEqual(item['objectLabel'],'label')
        self.assertEqual(item['objectSource'],'YOLO11s')
        self.assertAlmostEqual(item['objectConfidence'],.95,places=5)
        self.assertEqual(item['label'],'unknown')
        self.assertEqual(item['materialUnknownReason'],'UNSUPPORTED_REGION')
        self.assertEqual(item['objectStatus'],'NOT_BOTTLE')
    def test_material_detector_cannot_be_mistaken_for_a_part_detector(self):
        from trashsmart.pipeline import models
        candidate=Mock()
        candidate.model=SimpleNamespace(yaml={'yaml_file':'yolo11s.yaml','scale':'s'})
        candidate.names={0:'glass',1:'metal',2:'paper',3:'plastic'}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'detector.pt';path.write_bytes(b'fixture')
            with patch.object(models,'YOLO',return_value=candidate),patch.object(models,'PIPELINE_MODE','regions'):
                with self.assertRaisesRegex(ValueError,'object/body/cap/label'):models.load_yolo_model(path)
                candidate.names=dict(enumerate(REGIONS))
                models.load_yolo_model(path)
                self.assertIs(candidate.region_localizer,True)

    def test_single_detector_call_and_single_resnet_batch_preserve_overlapping_parts(self):
        d,c=detector(),Classifier()
        result=classify_regions(np.zeros((200,200,3),np.uint8),d,c,.25,.6,640,.7,threading.Lock())
        d.assert_called_once();self.assertIs(d.call_args.kwargs['agnostic_nms'],False)
        self.assertEqual(c.calls,1)
        self.assertEqual(len(result),1)
        self.assertEqual([p['region'] for p in result[0]['parts']],['body','cap','label'])
        self.assertEqual(result[0]['parts'][1]['material'],'plastic')
        self.assertEqual(result[0]['parts'][2]['material'],'unknown')
        self.assertEqual(result[0]['parts'][2]['bbox'],[40,80,160,130])

    def test_ambiguous_overlapping_bottles_never_get_arbitrary_shared_cap(self):
        rows=[dict(region='object',objectLabel='bottle',bbox=[0,0,100,100]),
              dict(region='object',objectLabel='bottle',bbox=[20,0,120,100]),
              dict(region='cap',objectLabel='cap',bbox=[30,10,40,20])]
        result=associate(rows)
        self.assertEqual(len(result),3)
        self.assertEqual(result[0]['parts'],[])
        self.assertEqual(result[1]['parts'],[])
        self.assertTrue(result[2]['associationUncertain'])

    def test_missing_cap_stays_unknown_and_unsupported_label_material_is_never_guessed(self):
        d=detector();d.return_value[0].boxes=d.return_value[0].boxes[:1]
        with patch('trashsmart.pipeline.storage.upload_image_bytes_to_cloudinary',return_value=None):
            result=response(np.zeros((200,200,3),np.uint8),d,Classifier(),conf=.25,iou=.6,
                image_size=640,threshold=.7,lock=threading.Lock())
        item=result['detections'][0]
        self.assertEqual(item['attributes']['capPresence']['value'],'unknown')
        self.assertEqual(item['attributes']['labelPresence']['value'],'unknown')
        self.assertEqual(item['objectLabel'],'bottle')
        self.assertEqual(item['attributes']['bodyMaterial']['value'],'plastic')
        self.assertTrue(item['needsConfirm'])

    def test_material_only_targets_do_not_count_as_semantic_errors(self):
        result=score(torch.tensor([[1.,0.],[0.,1.],[10.,0.]]),torch.tensor([0,1,-1]),('a','b'))
        self.assertEqual(result['samples'],2)
        self.assertEqual(result['accuracy'],1.)

    def test_body_uses_whole_bottle_material_with_explicit_provenance(self):
        with patch('trashsmart.pipeline.storage.upload_image_bytes_to_cloudinary',return_value=None):
            result=response(np.zeros((200,200,3),np.uint8),detector(),Classifier(),conf=.25,iou=.6,
                image_size=640,threshold=.7,lock=threading.Lock())
        body,cap,label=result['detections'][0]['components']
        self.assertEqual((body['material'],body['materialSource']),('plastic','WHOLE_OBJECT'))
        self.assertEqual(body['materialConfidence'],result['detections'][0]['confidence'])
        self.assertEqual((cap['material'],cap['materialSource']),('plastic','REGION_CLASSIFIER'))
        self.assertEqual(label['material'],'unknown')
        self.assertEqual(label['materialUnknownReason'],'UNSUPPORTED_REGION')
        self.assertEqual((result['imageWidth'],result['imageHeight']),(200,200))

    def test_unsupported_and_low_confidence_materials_have_different_reasons(self):
        class Uncertain(Classifier):
            def forward(self,images):
                logits=super().forward(images)
                logits['material'][:]=0
                return logits
        result=classify_regions(np.zeros((200,200,3),np.uint8),detector(),Uncertain(),.25,.6,640,.7,threading.Lock())
        self.assertEqual(result[0]['materialUnknownReason'],'LOW_CONFIDENCE')
        self.assertEqual(result[0]['parts'][0]['materialUnknownReason'],'UNSUPPORTED_REGION')
        self.assertEqual(result[0]['parts'][1]['materialUnknownReason'],'LOW_CONFIDENCE')
        self.assertEqual(result[0]['parts'][2]['materialUnknownReason'],'UNSUPPORTED_REGION')


class DataTests(unittest.TestCase):
    def test_active_release_preserves_baseline_and_checks_checksum(self):
        import hashlib,json
        from trashsmart.regions.deployment import selected_classifier
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.assertEqual(selected_classifier(root),root/'resnet50-regions.pth')
            candidate=root/'candidate.pth';candidate.write_bytes(b'validated fixture')
            pointer=root/'region-classifier-active.json'
            pointer.write_text(json.dumps(dict(file='candidate.pth',sha256=hashlib.sha256(candidate.read_bytes()).hexdigest())))
            self.assertEqual(selected_classifier(root),candidate)
            candidate.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'checksum'):selected_classifier(root)
            pointer.write_text(json.dumps(dict(file='../outside.pth',sha256='invalid')))
            with self.assertRaisesRegex(ValueError,'filename'):selected_classifier(root)

    def test_explicit_category_mapping_does_not_invent_material_of_a_label(self):
        self.assertEqual(semantic(dict(name='Glass bottle',supercategory='Bottle')),'bottle')
        self.assertEqual(material(dict(name='Metal bottle cap')),'metal')
        self.assertIsNone(material(dict(name='Bottle-Body-Label')))
        self.assertIsNone(material(dict(name='Drink carton')))

    def test_annotated_image_keeps_classifier_targets_and_rejects_cross_split_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            builder=Builder(Path(tmp)/'data')
            image=Image.new('RGB',(60,80),'red')
            builder.image(image,'train','one','spin','a.jpg',[('object',[0,0,60,80])],
                [([5,5,30,20],'label',None,'label',None)])
            self.assertEqual(builder.crops[0]['materialTarget'],-1)
            with self.assertRaisesRegex(ValueError,'leakage'):
                builder.image(image,'test','two','spin','b.jpg',[],[])


if __name__=='__main__':unittest.main()
