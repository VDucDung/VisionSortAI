import logging
import os
import sys
from pathlib import Path

import torch.nn as nn
from ultralytics import YOLO

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from trashsmart.pipeline.config import DEVICE, NUM_CLASSES, YOLO_MODEL_SCALE, YOLO_ARCHITECTURE, PIPELINE_MODE
from trashsmart.shared.model import load_resnet_checkpoint


logger = logging.getLogger(__name__)


def load_yolo_model(model_path: str):
    if not Path(model_path).is_file():
        raise FileNotFoundError(f"Missing YOLO checkpoint: {model_path}")
    logger.info(f"[YOLO] Loading model: {model_path}")
    model = YOLO(str(model_path))
    architecture = getattr(model.model, "yaml", {})
    if architecture.get("scale") != YOLO_MODEL_SCALE or "yolo11" not in str(architecture.get("yaml_file", "")).lower():
        raise ValueError(f"Configured pipeline requires {YOLO_ARCHITECTURE} weights; checkpoint architecture differs")
    names = list(model.names.values()) if isinstance(model.names, dict) else list(model.names)
    from trashsmart.regions import REGIONS
    if PIPELINE_MODE == "regions":
        if names != list(REGIONS):
            raise ValueError("Region YOLO requires object/body/cap/label weights; material checkpoints cannot locate parts")
        model.region_localizer = True
    elif not names or any(str(name).strip().lower() not in {"glass", "metal", "paper", "plastic", "bottle", "chai", "item"} for name in names):
        raise ValueError("Unsupported YOLO class mapping for the waste/ResNet50 pipeline")
    model.detector_architecture = YOLO_ARCHITECTURE
    model.eval()
    logger.info("[YOLO] Model loaded")
    return model


def detector_version(model):
    """Report the validated loaded model, never a hard-coded training target."""
    value = getattr(model, "detector_architecture", None)
    return value if isinstance(value, str) else "unknown"


def load_resnet_model(model_path: str, num_classes: int = NUM_CLASSES) -> nn.Module:
    if PIPELINE_MODE == "regions":
        from trashsmart.regions.model import load_model
        from trashsmart.pipeline.config import REGION_CLASSIFIER_PATH
        return load_model(REGION_CLASSIFIER_PATH, DEVICE)
    logger.info(f"[ResNet] Loading checkpoint: {model_path}")
    from trashsmart.attributes.model import load_model
    from trashsmart.pipeline.config import ATTRIBUTE_MODEL_PATH
    if os.getenv("RESNET_ATTRIBUTE_MODEL_PATH") and not ATTRIBUTE_MODEL_PATH.is_file():
        raise FileNotFoundError("Configured bottle attribute checkpoint does not exist")
    model = load_model(ATTRIBUTE_MODEL_PATH, model_path, DEVICE)
    logger.info(f"[ResNet] Model loaded (device={DEVICE})")
    return model
