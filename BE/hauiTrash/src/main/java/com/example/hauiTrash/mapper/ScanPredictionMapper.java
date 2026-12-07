package com.example.hauiTrash.mapper;

import com.example.hauiTrash.dto.YoloPredictResponseDTO;
import com.example.hauiTrash.entity.*;
import com.example.hauiTrash.service.MaterialCatalog;
import com.example.hauiTrash.service.BottleAttributes;
import java.time.Instant;
import java.util.Set;
import org.springframework.stereotype.Component;

/** Validates the AI contract and applies predictions inside the caller's transaction. */
@Component
public class ScanPredictionMapper {
    public void apply(AiRequest saved, YoloPredictResponseDTO result) {
        if (result.getImageWidth()!=null || result.getImageHeight()!=null) {
            Integer w=result.getImageWidth(),h=result.getImageHeight();
            if (w==null || h==null || w<1 || h<1 || w>8192 || h>8192 || (long)w*h>12_000_000)
                throw new IllegalStateException("Invalid source image dimensions");
            saved.setImageWidth(w);saved.setImageHeight(h);
        }
        saved.getDetections().clear();
        for (var detection : result.getDetections()) {
            Float confidence = detection.getConfidence();
            if (confidence == null || !Float.isFinite(confidence) || confidence < 0 || confidence > 1)
                throw new IllegalStateException("Model confidence must be in [0,1]");
            var material = MaterialCatalog.find(detection.getLabel());
            if (detection.getRegionType()!=null && !Set.of("object","body","cap","label").contains(detection.getRegionType()))
                throw new IllegalStateException("Invalid localized region type");
            if (detection.getObjectSource()!=null && !Set.of("YOLO11s","ResNet50").contains(detection.getObjectSource()))
                throw new IllegalStateException("Invalid object classification source");
            if (saved.getImageWidth()!=null && (detection.getX1()==null || detection.getY1()==null || detection.getX2()==null || detection.getY2()==null
                    || detection.getX1()<0 || detection.getY1()<0 || detection.getX2()<=detection.getX1() || detection.getY2()<=detection.getY1()
                    || detection.getX2()>saved.getImageWidth() || detection.getY2()>saved.getImageHeight()))
                throw new IllegalStateException("Object bbox outside source image");
            if (detection.getObjectLabel() != null) {
                if (!Set.of("bottle", "can", "cup", "container", "bag", "paper_item", "carton", "cap", "body", "label", "other", "unknown").contains(detection.getObjectLabel()))
                    throw new IllegalStateException("Invalid semantic object class");
                validConfidence(detection.getObjectConfidence());
            }
            var entity = Detection.builder().aiRequest(saved)
                .objectLabel(detection.getObjectLabel()).objectConfidence(detection.getObjectConfidence())
                .objectSource(detection.getObjectSource())
                .regionType(detection.getRegionType())
                .label(material == null ? detection.getLabel() : material.code())
                .labelDisplay(detection.getLabelDisplay() == null ? (material == null ? "Chưa xác định" : material.name()) : detection.getLabelDisplay())
                .confidence(confidence).materialUnknownReason(reason(detection.getMaterialUnknownReason())).annotatedUrl(result.getAnnotatedUrl()).cropUrl(detection.getCropUrl())
                .x1(detection.getX1()).y1(detection.getY1()).x2(detection.getX2()).y2(detection.getY2())
                .status(material == null || Boolean.TRUE.equals(detection.getNeedsConfirm()) ? "NEEDS_CONFIRM" : "DETECTED").build();
            attachComponents(entity, detection);
            if (detection.getAttributes() != null) {
                BottleAttributes.validate(detection.getAttributes(), true);
                validConfidence(detection.getDetectorConfidence());
                if (!Set.of("BOTTLE", "NOT_BOTTLE", "NEEDS_CONFIRM").contains(detection.getObjectStatus()))
                    throw new IllegalStateException("Invalid bottle object status");
                if (detection.getAttributeModelVersion() == null || detection.getAttributeModelVersion().length() > 160)
                    throw new IllegalStateException("Invalid attribute model version");
                entity.setAttributesJson(BottleAttributes.encode(detection.getAttributes()));
                entity.setDetectorConfidence(detection.getDetectorConfidence());
                entity.setObjectStatus(detection.getObjectStatus());
                entity.setAttributeModelVersion(detection.getAttributeModelVersion());
                if ("NEEDS_CONFIRM".equals(detection.getObjectStatus()) || "BOTTLE".equals(detection.getObjectStatus()) && detection.getAttributes().values().stream()
                        .anyMatch(a -> !Set.of("KNOWN", "NOT_APPLICABLE").contains(a.getStatus())))
                    entity.setStatus("NEEDS_CONFIRM");
            }
            saved.getDetections().add(entity);
        }
        if (result.getComponentsApiVersion() != null && result.getComponentsApiVersion() != 1)
            throw new IllegalStateException("Unsupported component API version");
        String version = result.getComponentModelVersion();
        if (version != null && version.length() > 160) throw new IllegalStateException("Model version too long");
        saved.setAnalysisMode("object_part_cascade".equals(result.getAnalysisMode()) ? "object_part_cascade" : saved.getDetections().stream().anyMatch(d -> d.getAttributesJson() != null) ? "bottle_attributes"
            : saved.getDetections().stream().anyMatch(d -> "COMPLETED".equals(d.getComponentAnalysisStatus())) ? "bottle_components" : "bottle");
        saved.setComponentModelVersion(version);
        saved.setAnnotatedUrl(result.getAnnotatedUrl());
        saved.setFinishedAt(Instant.now());
        saved.setStatus(RequestStatus.DONE);
    }

    private static void attachComponents(Detection parent, com.example.hauiTrash.dto.YoloPredictResponseDTO.DetectionDTO source) {
        String status = source.getComponentAnalysisStatus() == null ? "NOT_RUN" : source.getComponentAnalysisStatus();
        if (!Set.of("NOT_RUN", "MODEL_UNAVAILABLE", "COMPLETED", "FAILED").contains(status))
            throw new IllegalStateException("Invalid component analysis status");
        var components = source.getComponents();
        if (components != null && !components.isEmpty() && !"COMPLETED".equals(status))
            throw new IllegalStateException("Uncompleted component analysis cannot contain predictions");
        if (components != null && components.size() > 30) throw new IllegalStateException("Too many components per bottle");
        parent.setComponentAnalysisStatus(status);
        if (components == null) return;
        for (var c : components) {
            if (c == null || c.getPartType() == null || !Set.of("cap", "body", "label").contains(c.getPartType()))
                throw new IllegalStateException("Invalid component type");
            if (c.getMaterial() == null || !Set.of("glass", "metal", "paper", "plastic", "unknown").contains(c.getMaterial()))
                throw new IllegalStateException("Invalid component material");
            validConfidence(c.getDetectionConfidence()); validConfidence(c.getMaterialConfidence());
            if (c.getX1() == null || c.getY1() == null || c.getX2() == null || c.getY2() == null
                || parent.getX1() == null || parent.getY1() == null || parent.getX2() == null || parent.getY2() == null
                || c.getX1() < parent.getX1() || c.getY1() < parent.getY1() || c.getX2() > parent.getX2() || c.getY2() > parent.getY2()
                || c.getX1() < 0 || c.getY1() < 0 || c.getX1() >= c.getX2() || c.getY1() >= c.getY2())
                throw new IllegalStateException("Component bbox must be inside its parent bottle");
            parent.getComponents().add(DetectionComponent.builder().detection(parent).partType(c.getPartType()).material(c.getMaterial())
                .materialSource(source(c.getMaterialSource())).materialUnknownReason(reason(c.getMaterialUnknownReason()))
                .detectionConfidence(c.getDetectionConfidence()).materialConfidence(c.getMaterialConfidence())
                .x1(c.getX1()).y1(c.getY1()).x2(c.getX2()).y2(c.getY2())
                .status("unknown".equals(c.getMaterial()) || Boolean.TRUE.equals(c.getNeedsConfirm()) ? "NEEDS_CONFIRM" : "DETECTED").build());
        }
    }

    private static void validConfidence(Float value) {
        if (value == null || !Float.isFinite(value) || value < 0 || value > 1)
            throw new IllegalStateException("Component confidence must be in [0,1]");
    }
    private static String reason(String value) {
        if (value!=null && !Set.of("LOW_CONFIDENCE","UNSUPPORTED_REGION").contains(value))
            throw new IllegalStateException("Invalid material abstention reason");
        return value;
    }
    private static String source(String value) {
        if (value!=null && !Set.of("WHOLE_OBJECT","REGION_CLASSIFIER").contains(value))
            throw new IllegalStateException("Invalid component material provenance");
        return value;
    }
}
