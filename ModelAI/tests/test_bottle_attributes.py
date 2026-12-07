import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import torch
import numpy as np
from trashsmart.attributes import HEADS, decode
from trashsmart.attributes.model import BottleResNet50
from trashsmart.attributes.data import labels, prepare
from trashsmart.attributes.training import masked_loss, train


class AttributeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)

    def output(self):
        return {k: torch.tensor([[0., 8.] + [0.] * (len(v)-2)]) for k, v in HEADS.items()}

    def model_metadata(self, trained=None):
        return SimpleNamespace(trained_heads=list(HEADS) if trained is None else trained, thresholds={})

    def test_one_real_resnet50_backbone_produces_five_heads(self):
        model = BottleResNet50().eval()
        calls = []
        handle = model.backbone.register_forward_hook(lambda *args: calls.append(1))
        with torch.inference_mode():
            outputs = model(torch.zeros(2, 3, 32, 32))
        handle.remove()
        self.assertEqual(calls, [1])
        self.assertEqual({k: tuple(v.shape) for k, v in outputs.items()}, {k: (2, len(v)) for k, v in HEADS.items()})

    def test_untrained_heads_never_become_predictions(self):
        decoded = decode(self.output(), self.model_metadata(["bodyMaterial"]), .7)[0]
        self.assertEqual(decoded["capPresence"]["status"], "MODEL_UNAVAILABLE")
        self.assertEqual(decoded["capMaterial"]["value"], "unknown")
        self.assertFalse(decoded["bodyMaterial"]["verified"])

    def test_five_head_checkpoint_roundtrip_and_wrong_architecture_rejected(self):
        from trashsmart.attributes.model import load_model
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.pth"
            model = BottleResNet50().eval()
            checkpoint = {"architecture": model.architecture, "trainingScope": "bottle-attributes",
                          "classes": {k: list(v) for k, v in HEADS.items()}, "trainedHeads": list(HEADS),
                          "state_dict": model.state_dict(), "thresholds": {k: .8 for k in HEADS}, "version": "fixture"}
            torch.save(checkpoint, path)
            restored = load_model(path, "unused", torch.device("cpu"))
            self.assertEqual(restored.trained_heads, tuple(HEADS))
            self.assertEqual(restored.thresholds["capPresence"], .8)
            with torch.inference_mode():
                self.assertTrue(torch.equal(model(torch.zeros(1,3,32,32))["capMaterial"], restored(torch.zeros(1,3,32,32))["capMaterial"]))
            checkpoint["architecture"] = "resnet18"; torch.save(checkpoint, path)
            with self.assertRaisesRegex(ValueError, "compatible five-head"):
                load_model(path, "unused", torch.device("cpu"))

    def test_absent_means_not_applicable_but_uncertain_presence_does_not(self):
        outputs = self.output()
        outputs["capPresence"] = torch.tensor([[9., 0.]])
        outputs["labelPresence"] = torch.zeros(1, 2)
        row = decode(outputs, self.model_metadata(), .7)[0]
        self.assertEqual(row["capMaterial"]["status"], "NOT_APPLICABLE")
        self.assertEqual(row["labelMaterial"]["status"], "UNKNOWN")

    def test_nonfinite_logits_and_inconsistent_batch_are_rejected(self):
        outputs = self.output(); outputs["bodyMaterial"][0, 0] = float("nan")
        with self.assertRaises(ValueError): decode(outputs, self.model_metadata(), .7)

    def test_unknown_targets_have_no_gradient(self):
        outputs = {k: torch.zeros(2, len(v), requires_grad=True) for k, v in HEADS.items()}
        targets = {k: torch.tensor([-1, -1]) for k in HEADS}
        targets["bodyMaterial"][0] = 3
        loss = masked_loss(outputs, targets); loss.backward()
        self.assertIsNone(outputs["capMaterial"].grad)
        self.assertEqual(float(outputs["bodyMaterial"].grad[1].abs().sum()), 0)

    def test_exhaustive_visible_parts_do_not_establish_absence(self):
        bottle = {"partsExhaustive": True, "components": []}
        self.assertEqual(labels(bottle)["capPresence"], -1)
        bottle["attributes"] = {"capPresence": {"value": "absent", "verified": True, "basis": "Checked full physical bottle"}}
        self.assertEqual(labels(bottle)["capPresence"], 0)
        self.assertEqual(labels(bottle)["capMaterial"], -1)

    def test_material_requires_verified_evidence(self):
        bottle = {"components": [{"partType": "cap", "material": "plastic", "materialVerified": False}]}
        self.assertEqual(labels(bottle)["capPresence"], 1)
        self.assertEqual(labels(bottle)["capMaterial"], -1)

    def test_prepare_masks_missing_labels_and_training_refuses_insufficient_data(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root/"02_annotations").mkdir()
            Image.new("RGB", (30, 30), "white").save(root/"photo.png")
            record = {"image": "photo.png", "groupId": "physical-1", "split": "train", "annotationReviewed": True,
                      "bottles": [{"id": "one", "bbox": [0, 0, 30, 30], "components": [{"partType": "cap", "material": "unknown"}]}]}
            (root/"02_annotations/annotations.jsonl").write_text(json.dumps(record), encoding="utf-8")
            result = prepare(root, root/"export")
            self.assertFalse(result["readyForFiveHeadTraining"])
            self.assertEqual(result["records"][0]["targets"]["labelPresence"], -1)
            with self.assertRaisesRegex(ValueError, "Insufficient verified"):
                train(root/"export", root/"training", "unused.pth")
            self.assertFalse((root/"training").exists())

    def test_pipeline_crops_each_bottle_and_calls_one_classifier_once(self):
        from trashsmart.pipeline import inference
        boxes = [SimpleNamespace(conf=torch.tensor(.9), cls=torch.tensor(0), xyxy=torch.tensor([[0, 0, 24, 32]])),
                 SimpleNamespace(conf=torch.tensor(.8), cls=torch.tensor(0), xyxy=torch.tensor([[24, 0, 48, 32]]))]
        detector = Mock(return_value=[SimpleNamespace(boxes=boxes, names={0: "item"})])
        classifier = Mock(return_value={k: torch.tensor([[0., 8.] + [0.]*(len(v)-2)]).repeat(2, 1) for k,v in HEADS.items()})
        classifier.trained_heads = list(HEADS); classifier.thresholds = {}; classifier.model_version = "fixture"
        with patch.object(inference, "upload_image_bytes_to_cloudinary", return_value=None), patch.object(inference, "upload_crop_to_cloudinary", return_value=None):
            response = inference.process_image(np.zeros((32, 48, 3), np.uint8), detector, classifier, inference_lock=threading.Lock())
        classifier.assert_called_once()
        self.assertEqual(classifier.call_args.args[0].shape[0], 2)
        self.assertEqual(response["count"], 2)
        self.assertTrue(response["requiresConfirmation"])
        self.assertEqual(response["detections"][0]["objectStatus"], "NEEDS_CONFIRM")
        self.assertEqual(set(response["detections"][0]["attributes"]), set(HEADS))
        self.assertNotIn("components", response["detections"][0])


if __name__ == "__main__": unittest.main()
