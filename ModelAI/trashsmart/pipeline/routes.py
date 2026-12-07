"""HTTP adapters. Services are injected so request handling never owns models."""
import logging
from typing import Any, Dict, Optional
import anyio
from fastapi import APIRouter, File, UploadFile
from fastapi.responses import JSONResponse
from trashsmart.pipeline.config import (
    CLASS_NAMES, RESNET_CONF_THRESHOLD, CONF_THRESHOLD, YOLO_IOU_THRESHOLD,
    YOLO_ARCHITECTURE, YOLO_MODEL_PATH,
    PIPELINE_MODE, REGION_CLASSIFIER_PATH,
)
from trashsmart.pipeline.models import detector_version
from trashsmart.pipeline.input_limits import read_upload, ImageInputError
from trashsmart.pipeline.schemas import PredictUrlRequest
from trashsmart.attributes import HEADS
from trashsmart.regions import OBJECTS


def component_capabilities():
    if PIPELINE_MODE == "regions":
        return {"status": "INTEGRATED", "partTypes": ["body", "cap", "label"], "separateDetector": False}
    return {"status": "RETIRED", "replacement": "bottle_attributes"}

logger = logging.getLogger(__name__)


def create_router(*, get_models, process_image, download_image_to_cv2):
    router = APIRouter()
    _health_limiter = anyio.CapacityLimiter(1)

    @router.get("/metadata")
    async def metadata():
        """Lightweight integration contract; does not load weights or run inference."""
        from trashsmart.pipeline.input_limits import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS, MAX_IMAGE_SIDE
        return {
            "apiVersion": "1",
            "analysisMode": "object_part_cascade" if PIPELINE_MODE == "regions" else "bottle_attributes",
            "detectorArchitecture": YOLO_ARCHITECTURE,
            "detectorCheckpointPresent": YOLO_MODEL_PATH.is_file(),
            "detectorScope": "object_body_cap_label" if PIPELINE_MODE == "regions" else "waste_material_groups",
            "bottleIdentityRequiresConfirmation": PIPELINE_MODE != "regions",
            "classifierCheckpointPresent": REGION_CLASSIFIER_PATH.is_file() if PIPELINE_MODE == "regions" else None,
            "classifierArchitecture": "ResNet50",
            "regionClasses": ["object", "body", "cap", "label"] if PIPELINE_MODE == "regions" else None,
            "objectClasses": list(OBJECTS) if PIPELINE_MODE == "regions" else None,
            "requiresConfirmationWhenUncertain": True,
            "attributeSchemaVersion": 1,
            "attributeClasses": {k: list(v) for k, v in HEADS.items()},
            "separateComponentModel": False,
            "materialCodes": list(CLASS_NAMES),
            "unknownLabel": "unknown",
            "confidenceSource": "resnet50",
            "confidenceRange": [0, 1],
            "confirmationThreshold": RESNET_CONF_THRESHOLD,
            "detectorConfidence": CONF_THRESHOLD,
            "detectorIou": YOLO_IOU_THRESHOLD,
            "maxImageBytes": MAX_IMAGE_BYTES,
            "maxImagePixels": MAX_IMAGE_PIXELS,
            "maxImageSide": MAX_IMAGE_SIDE,
            "components": component_capabilities(),
        }

    @router.get("/health")
    async def health():
        try:
            models = await anyio.to_thread.run_sync(get_models, limiter=_health_limiter)
        except Exception:
            logger.exception("Model readiness failed")
            return JSONResponse({"status": "unavailable", "modelsReady": False}, status_code=503)
        heads = getattr(models[1], "trained_heads", ())
        heads = list(heads) if isinstance(heads, (list, tuple)) else []
        if getattr(models[0], "region_localizer", False) is True:
            return {"status": "ok", "modelsReady": True, "components": component_capabilities(),
                    "analysisMode": "object_part_cascade", "modelVersions": {"detector": "YOLO11s", "classifier": "ResNet50"},
                    "classifierReadiness": {"trainedHeads": heads,
                        "checkpointVersion": getattr(models[1],"model_version","unknown"),
                        "partMaterialClasses": getattr(models[1],"part_material_classes",{}),
                        "partMaterialThresholds": getattr(models[1],"part_material_thresholds",{}),
                        "materialSupportedRegions": list(models[1].material_supported_regions),
                        "labelMaterialAvailable": "label" in models[1].material_supported_regions}}
        return {"status": "ok", "modelsReady": True, "components": component_capabilities(),
                "modelVersions": {"detector": detector_version(models[0]), "classifier": "ResNet50"},
                "attributeReadiness": {"trainedHeads": heads, "fullyTrained": set(heads) == set(HEADS)}}

    @router.get("/live")
    async def live():
        return {"status": "ok"}

    @router.post("/predict-image")
    def predict_image(file: UploadFile = File(...)):
        return predict_uploaded_image(file)

    def predict_uploaded_image(file: UploadFile, request_id: Optional[int] = None):
        """Sync endpoints run decoding, inference and uploads in FastAPI's thread pool."""
        try:
            img = read_upload(file.file)
            yolo_model, resnet_model = get_models()
            result = process_image(img, yolo_model, resnet_model, request_id=request_id)
            return JSONResponse(content=result, status_code=200)
        except ImageInputError as e:
            return JSONResponse({"error": str(e)}, status_code=e.status_code)
        except Exception:
            logger.exception("Prediction/upload failed")
            return JSONResponse({"error": "Prediction/upload failed"}, status_code=500)

    @router.post("/predict-image-url")
    def predict_image_url(req: PredictUrlRequest) -> Dict[str, Any]:
        try:
            img = download_image_to_cv2(str(req.image_url))
        except ImageInputError as e:
            return JSONResponse({"error": str(e)}, status_code=e.status_code)
        except Exception:
            logger.exception("Image URL download failed")
            return JSONResponse(
                {"error": "Failed to download/decode image"},
                status_code=400,
            )

        if img is None:
            return JSONResponse({"error": "Invalid image data"}, status_code=400)

        try:
            yolo_model, resnet_model = get_models()
            result = process_image(
                img,
                yolo_model,
                resnet_model,
                request_id=req.request_id,
                original_image_url=str(req.image_url),
                conf=req.conf,
                iou=req.iou,
            )
            return result
        except Exception:
            logger.exception("URL prediction/upload failed")
            return JSONResponse({"error": "Predict/upload failed"}, status_code=500)

    @router.post("/predict-image-json")
    def predict_image_json(
        file: UploadFile = File(...),
        request_id: Optional[int] = None
    ):
        return predict_uploaded_image(file, request_id=request_id)

    return router
