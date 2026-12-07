import os
import sys
from pathlib import Path

import torch
from dotenv import load_dotenv

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

from trashsmart.shared.constants import IMAGENET_MEAN, IMAGENET_STD


MODELS_DIR = PROJECT_ROOT / "trashsmart" / "models"
PIPELINE_MODE = os.getenv("PIPELINE_MODE", "regions")
if PIPELINE_MODE not in {"regions", "material"}:
    raise ValueError("PIPELINE_MODE must be regions or material (explicit legacy rollback)")
from trashsmart.regions.deployment import selected_classifier
REGION_CLASSIFIER_PATH = (Path(os.environ['RESNET_REGION_MODEL_PATH']) if os.getenv('RESNET_REGION_MODEL_PATH')
                          else selected_classifier(MODELS_DIR) if PIPELINE_MODE=='regions'
                          else MODELS_DIR/'resnet50-regions.pth')
if not REGION_CLASSIFIER_PATH.is_absolute():
    REGION_CLASSIFIER_PATH = PROJECT_ROOT / REGION_CLASSIFIER_PATH

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

from trashsmart.shared.classes import CLASS_NAMES
NUM_CLASSES = len(CLASS_NAMES)
YOLO_OBJECT_LABEL = os.getenv("YOLO_OBJECT_LABEL", "chai")

# New deployment is a four-class YOLO11s. Historical best_new.pt stays available
# to legacy benchmarks and is never silently relabelled as a Small model.
YOLO_MODEL_PATH = Path(os.getenv("YOLO_WASTE_MODEL_PATH") or
                       os.getenv("YOLO_BOTTLE_MODEL_PATH", str(MODELS_DIR / "yolo11s-waste.pt")))
if PIPELINE_MODE == "regions":
    YOLO_MODEL_PATH = Path(os.getenv("YOLO_REGION_MODEL_PATH", str(MODELS_DIR / "yolo11s-regions.pt")))
if not YOLO_MODEL_PATH.is_absolute():
    YOLO_MODEL_PATH = PROJECT_ROOT / YOLO_MODEL_PATH
YOLO_MODEL_SCALE = os.getenv("YOLO_MODEL_SCALE", "s")
if YOLO_MODEL_SCALE not in {"n", "s"}:
    raise ValueError("YOLO_MODEL_SCALE must be n (explicit rollback) or s")
YOLO_ARCHITECTURE = "YOLO11" + YOLO_MODEL_SCALE
ATTRIBUTE_MODEL_PATH = Path(os.getenv("RESNET_ATTRIBUTE_MODEL_PATH", str(MODELS_DIR / "bottle-resnet50.pth")))
if not ATTRIBUTE_MODEL_PATH.is_absolute():
    ATTRIBUTE_MODEL_PATH = PROJECT_ROOT / ATTRIBUTE_MODEL_PATH
# Crops and full-frame classification have different validation distributions.
# A dedicated deployment override leaves the legacy training/evaluation path intact.
RESNET_MODEL_PATH = Path(os.getenv("RESNET_CROP_MODEL_PATH") or
                         os.getenv("RESNET_MODEL_PATH", MODELS_DIR / "best_resnet50_model1.pth"))
if not RESNET_MODEL_PATH.is_absolute():
    RESNET_MODEL_PATH = PROJECT_ROOT / RESNET_MODEL_PATH
ESRGAN_MODEL_PATH = Path(os.getenv("ESRGAN_MODEL_PATH", MODELS_DIR / "RealESRGAN_x4plus.pth"))

CONF_THRESHOLD = float(os.getenv("YOLO_CONF_THRESHOLD", "0.35"))
YOLO_IMG_SIZE = int(os.getenv("YOLO_IMG_SIZE", "640"))
YOLO_IOU_THRESHOLD = float(os.getenv("YOLO_IOU_THRESHOLD", "0.6"))
YOLO_TTA = os.getenv("YOLO_TTA", "0") == "1"
# Suppress duplicate boxes across coarse material classes before ResNet inference.
YOLO_AGNOSTIC_NMS = os.getenv("YOLO_AGNOSTIC_NMS", "1") == "1"
if PIPELINE_MODE == "regions":
    YOLO_AGNOSTIC_NMS = False  # Whole, body and label legitimately overlap.

RESNET_RESIZE = int(os.getenv("RESNET_RESIZE", "256"))
from trashsmart.shared.resnet_config import (
    RESNET_INPUT_SIZE, FIX_LOW_LIGHT, FIX_MOTION_BLUR,
    LOW_LIGHT_BRIGHTNESS_THRESHOLD, BLUR_LAPLACIAN_THRESHOLD,
)
RESNET_CONF_THRESHOLD = float(os.getenv("RESNET_CONF_THRESHOLD", "0.5"))

FIX_RESIZE_BLUR = os.getenv("FIX_RESIZE_BLUR", "1") == "1"

# FIX_ESRGAN = os.getenv("FIX_ESRGAN", "1") == "1"
FIX_ESRGAN = os.getenv("FIX_ESRGAN", "0") == "1"
ESRGAN_SMART_MODE = os.getenv("ESRGAN_SMART_MODE", "1") == "1"
ESRGAN_ANIME_MODE = os.getenv("ESRGAN_ANIME_MODE", "0") == "1"
ESRGAN_TARGET_SIZE = int(os.getenv("ESRGAN_TARGET_SIZE", "512"))
ESRGAN_SCALE = int(os.getenv("ESRGAN_SCALE", "4"))
ESRGAN_TILE = int(os.getenv("ESRGAN_TILE", "256"))
ESRGAN_TILE_PAD = int(os.getenv("ESRGAN_TILE_PAD", "10"))
ESRGAN_PRE_PAD = int(os.getenv("ESRGAN_PRE_PAD", "0"))
ESRGAN_FP32 = os.getenv("ESRGAN_FP32", "0") == "1"

SMALL_CROP_THRESHOLD = int(os.getenv("SMALL_CROP_THRESHOLD", "120"))
MIN_CROP_SIZE = int(os.getenv("MIN_CROP_SIZE", "10"))

OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", PROJECT_ROOT / "outputs" / "predict1"))
CROPS_DIR = OUTPUT_DIR / "crops"
INPUT_IMAGE = Path(os.getenv("INPUT_IMAGE", r"C:\trash_classification\source6\dataset_new\plastic\248_jpg.rf.3baf2dc89356f46790fe4be8b08a5837.jpg"))

CAMERA_INDEX = int(os.getenv("CAMERA_INDEX", "0"))
CAMERA_WIDTH = int(os.getenv("CAMERA_WIDTH", "1280"))
CAMERA_HEIGHT = int(os.getenv("CAMERA_HEIGHT", "720"))
CAMERA_FPS = int(os.getenv("CAMERA_FPS", "30"))
WINDOW_NAME = os.getenv("WINDOW_NAME", "Trash Classifier")

BOX_COLOR = (0, 255, 0)
BOX_THICKNESS = 3
FONT_SCALE = 0.9
FONT_THICKNESS = 2
