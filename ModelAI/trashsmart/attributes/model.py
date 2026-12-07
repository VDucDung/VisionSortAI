"""Shared ResNet50 backbone and five heads. No second classifier or part detector."""
import math
from pathlib import Path
import torch
from torch import nn
from torchvision.models import resnet50
from trashsmart.shared.model import load_resnet_checkpoint
from . import HEADS


class BottleResNet50(nn.Module):
    architecture = "BottleResNet50"

    def __init__(self):
        super().__init__()
        network = resnet50(weights=None)
        self.backbone = nn.Sequential(*list(network.children())[:-1])
        self.heads = nn.ModuleDict({key: nn.Linear(2048, len(classes)) for key, classes in HEADS.items()})
        self.trained_heads = ()
        self.thresholds = {}
        self.model_version = "resnet50-untrained"
        self.legacy_body = None

    def forward(self, image):
        features = self.backbone(image).flatten(1)
        return {name: (self.legacy_body(features) if name == "bodyMaterial" and self.legacy_body is not None
                       else self.heads[name](features)) for name in HEADS}


def load_model(attribute_path, legacy_path, device):
    model = BottleResNet50()
    if Path(attribute_path).is_file():
        checkpoint = torch.load(attribute_path, map_location=device, weights_only=True)
        if (checkpoint.get("architecture") != model.architecture or
                checkpoint.get("trainingScope") != "bottle-attributes" or
                checkpoint.get("classes") != {k: list(v) for k, v in HEADS.items()}):
            raise ValueError("Not a compatible five-head bottle ResNet50 checkpoint")
        model.load_state_dict(checkpoint["state_dict"], strict=True)
        trained = checkpoint.get("trainedHeads", [])
        if not trained or len(set(trained)) != len(trained) or set(trained) - set(HEADS):
            raise ValueError("Invalid trained-head metadata")
        thresholds = checkpoint.get("thresholds", {})
        if set(thresholds) - set(HEADS) or any(not isinstance(v, (float, int)) or not math.isfinite(v) or not 0 <= v <= 1 for v in thresholds.values()):
            raise ValueError("Invalid attribute thresholds")
        model.trained_heads = tuple(trained)
        model.thresholds = thresholds
        model.model_version = str(checkpoint.get("version", "resnet50-bottle-attributes"))[:160]
    else:
        # Reuse only existing material weights. New/random heads are never reported as predictions.
        legacy = load_resnet_checkpoint(legacy_path, num_classes=4, device=device)
        model.backbone = legacy.base_model
        model.legacy_body = legacy.classifier
        del model.heads["bodyMaterial"]
        model.trained_heads = ("bodyMaterial",)
        model.model_version = "resnet50-material-initialization-only"
    return model.to(device).eval()
