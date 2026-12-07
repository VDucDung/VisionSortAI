import tempfile
import json
import shutil
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import torch

from trashsmart.attributes import HEADS
from trashsmart.yolo_training.yolo11s_workflow import normalize_label, prepare, verify_data, install_release, sha256, CLASSES


class AnnotationTests(unittest.TestCase):
    def fixture_source(self, root):
        from PIL import Image
        source = root/'source'
        source.mkdir()
        (source/'data.yaml').write_text(json.dumps(dict(names=CLASSES)))
        for s,split in enumerate(('train','valid','test')):
            (source/split/'images').mkdir(parents=True)
            (source/split/'labels').mkdir()
            for c in range(4):
                Image.new('RGB',(24,24),(s*50,c*50,50)).save(source/split/'images'/f'{c}.png')
                (source/split/'labels'/f'{c}.txt').write_text(f'{c} .5 .5 .5 .5\n')
        baseline=root/'baseline.pt'
        baseline.write_bytes(b'fixture weights')
        return source, baseline

    def test_snapshot_verifies_across_platforms_and_rejects_changed_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source, baseline=self.fixture_source(root)
            output=root/'bundle'
            prepare(source,output,baseline)
            self.assertEqual(verify_data(output)['classes'],CLASSES)
            label=output/'dataset/train/labels/0.txt'
            self.assertNotIn(b'\r\n',label.read_bytes())
            label.write_text('0 .5 .5 .2 .2\n')
            with self.assertRaisesRegex(ValueError,'Frozen dataset label changed'):
                verify_data(output)

    def test_decoded_cross_split_duplicate_blocks_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source,baseline=self.fixture_source(root)
            shutil.copy2(source/'train/images/0.png',source/'valid/images/0.png')
            with self.assertRaisesRegex(ValueError,'decoded-pixel leakage'):
                prepare(source,root/'bundle',baseline)
            self.assertFalse((root/'bundle').exists())

    def test_material_ids_survive_box_and_polygon_conversion(self):
        result = normalize_label('3 .5 .5 .2 .4\n2 .1 .1 .4 .1 .4 .6 .1 .6')
        self.assertEqual([row.split()[0] for row in result.splitlines()], ['3', '2'])
        self.assertAlmostEqual(float(result.splitlines()[1].split()[3]), .3)

    def test_corrupt_labels_fail_before_training(self):
        for row in ('4 .5 .5 .2 .2', '1 nan .5 .2 .2', '1 .1 .1 .8 .8', '0 .5 .5 0 .2'):
            with self.subTest(row=row), self.assertRaises(ValueError):
                normalize_label(row)


class DeploymentTests(unittest.TestCase):
    def test_incomplete_or_tampered_release_keeps_active_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            bundle=root/'bundle';bundle.mkdir()
            (bundle/'dataset-manifest.json').write_text('{}')
            results=root/'results';results.mkdir()
            checkpoint=results/'yolo11s-waste.pt';checkpoint.write_bytes(b'candidate')
            active=root/'active.pt';active.write_bytes(b'original')
            protocol=dict(status='interrupted',architecture='YOLO11s',classes=CLASSES,settings=dict(single_cls=False),
                          datasetManifestSha256=sha256(bundle/'dataset-manifest.json'),checkpointSha256=sha256(checkpoint))
            report=dict(datasetManifestSha256=protocol['datasetManifestSha256'],checkpointSha256=sha256(checkpoint))
            (results/'evaluation.json').write_text(json.dumps(report))
            for tampered in (False,True):
                if tampered:
                    protocol['status']='complete'
                    checkpoint.write_bytes(b'changed')
                (results/'protocol.json').write_text(json.dumps(protocol))
                with self.assertRaisesRegex(ValueError,'Incomplete or mismatched'):
                    install_release(results,bundle,active)
                self.assertEqual(active.read_bytes(),b'original')

    def test_loader_checks_actual_scale_instead_of_filename(self):
        from trashsmart.pipeline import models
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'looks-like-yolo11s.pt'
            path.write_bytes(b'fixture')
            candidate = Mock()
            candidate.model = SimpleNamespace(yaml={'yaml_file':'yolo11s.yaml', 'scale':'n'})
            candidate.names = {0:'item'}
            with patch.object(models, 'YOLO', return_value=candidate), patch.object(models, 'YOLO_MODEL_SCALE', 's'), patch.object(models, 'PIPELINE_MODE', 'material'):
                with self.assertRaisesRegex(ValueError, 'checkpoint architecture differs'):
                    models.load_yolo_model(path)
                candidate.model.yaml['scale'] = 's'
                models.load_yolo_model(path)
                self.assertEqual(models.detector_version(candidate), 'YOLO11s')

    def test_general_waste_is_retained_without_inventing_bottle_parts(self):
        from trashsmart.pipeline import inference
        boxes = [SimpleNamespace(conf=torch.tensor(.9), cls=torch.tensor(i),
                                 xyxy=torch.tensor([[i*16,0,i*16+16,32]])) for i in range(4)]
        detector = Mock(return_value=[SimpleNamespace(boxes=boxes, names={0:'glass',1:'metal',2:'paper',3:'plastic'})])
        detector.detector_architecture = 'YOLO11s'
        classifier = Mock(return_value={k:torch.tensor([[0.,8.]+[0.]*(len(v)-2)]).repeat(4,1) for k,v in HEADS.items()})
        classifier.trained_heads = list(HEADS)
        classifier.thresholds = {}
        classifier.model_version = 'fixture'
        with patch.object(inference, 'upload_image_bytes_to_cloudinary', return_value=None), patch.object(inference, 'upload_crop_to_cloudinary', return_value=None):
            response = inference.process_image(np.zeros((32,64,3),np.uint8),detector,classifier,inference_lock=threading.Lock())
        classifier.assert_called_once()
        self.assertEqual(response['count'],4)
        self.assertEqual(response['modelVersions']['detector'],'YOLO11s')
        for item in response['detections']:
            self.assertEqual(item['objectStatus'],'NEEDS_CONFIRM')
            self.assertTrue(item['needsConfirm'])
            self.assertEqual(item['attributes']['capPresence']['value'],'unknown')
            self.assertEqual(item['attributes']['labelMaterial']['value'],'unknown')


if __name__ == '__main__':
    unittest.main()
