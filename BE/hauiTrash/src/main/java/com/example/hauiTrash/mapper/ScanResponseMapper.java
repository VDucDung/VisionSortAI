package com.example.hauiTrash.mapper;

import com.example.hauiTrash.dto.AiResponseDetailsDTO;
import com.example.hauiTrash.entity.*;
import com.example.hauiTrash.service.MaterialCatalog;
import com.example.hauiTrash.service.BottleAttributes;
import com.example.hauiTrash.service.BottleKnowledgeGraph;
import com.example.hauiTrash.service.ScanPipelines;
import java.util.Locale;
import java.util.Objects;
import org.springframework.stereotype.Component;

/** Builds scan responses without database access or AI side effects. */
@Component
public class ScanResponseMapper {
    public AiResponseDetailsDTO toDetail(AiRequest request) {
        var detections = request.getDetections().stream().map(d -> {
            var material = MaterialCatalog.find(d.getLabel());
            var attributes = BottleAttributes.effective(d.getAttributesJson(), d.getConfirmedAttributesJson());
            var body = attributes.get("bodyMaterial");
            if (body != null && "KNOWN".equals(body.getStatus())) material = MaterialCatalog.find(body.getValue());
            boolean generalWaste = "NOT_BOTTLE".equals(d.getObjectStatus());
            boolean bottle = java.util.Set.of("BOTTLE", "CONFIRMED_BOTTLE").contains(java.util.Objects.toString(d.getObjectStatus(), ""));
            var guidance = attributes.isEmpty() || generalWaste ? null : BottleKnowledgeGraph.recommend(attributes, d.getObjectStatus());
            boolean uncertain = !attributes.isEmpty() && !generalWaste && (!bottle
                || attributes.values().stream().anyMatch(a -> !java.util.Set.of("KNOWN", "NOT_APPLICABLE").contains(a.getStatus())));
            return AiResponseDetailsDTO.DetectionDTO.builder().id(d.getId()).label(material == null ? d.getLabel() : material.code())
                .labelDisplay(bottle && body != null && "KNOWN".equals(body.getStatus()) && material != null ? "Chai · " + material.name().toLowerCase(Locale.ROOT) : d.getLabelDisplay())
                .objectLabel(d.getObjectLabel()).objectConfidence(d.getObjectConfidence())
                .objectSource(d.getObjectSource())
                .regionType(d.getRegionType())
                .confidence(d.getConfidence()).materialUnknownReason(d.getMaterialUnknownReason()).status(uncertain ? "NEEDS_CONFIRM" : d.getStatus())
                .attributes(attributes).predictedAttributes(BottleAttributes.decode(d.getAttributesJson()))
                .detectorConfidence(d.getDetectorConfidence()).objectStatus(d.getObjectStatus())
                .attributeModelVersion(d.getAttributeModelVersion()).guidance(guidance)
                .attributeConfirmationBasis(d.getAttributeConfirmationBasis()).attributeConfirmedAt(d.getAttributeConfirmedAt())
                .annotatedUrl(d.getAnnotatedUrl()).cropUrl(d.getCropUrl())
                .x1(d.getX1()).y1(d.getY1()).x2(d.getX2()).y2(d.getY2()).quantity(1)
                .material(material == null ? null : material.name()).trashType(material == null ? "Chưa xác định" : "Có thể tái chế")
                .binCode(material == null ? null : material.code()).binName(material == null ? "Cần kiểm tra thêm" : "Thu gom " + material.name().toLowerCase(Locale.ROOT))
                .binColorCode(material == null ? "#718096" : material.color())
                .action(guidance != null ? String.join(" ", (java.util.List<String>) guidance.get("steps"))
                    : generalWaste && material != null ? material.guidance() + " Đây là hướng dẫn tham khảo. Cần kiểm tra vật liệu và điều kiện của điểm tiếp nhận tại địa phương."
                    : "Lượt quét cũ chưa có đủ thuộc tính. Quét ảnh mới và kiểm tra yêu cầu của điểm thu gom.")
                .componentAnalysisStatus(d.getComponentAnalysisStatus() == null ? "NOT_RUN" : d.getComponentAnalysisStatus())
                .components(d.getComponents().stream().map(c -> componentDetail(c,attributes,bottle,request.getAnalysisMode())).toList()).build();
        }).toList();
        String annotated = request.getAnnotatedUrl();
        if (annotated == null) annotated = detections.stream().map(AiResponseDetailsDTO.DetectionDTO::getAnnotatedUrl)
            .filter(Objects::nonNull).findFirst().orElse(null);
        return AiResponseDetailsDTO.builder().id(request.getId()).accountId(request.getAccount() == null ? null : request.getAccount().getId())
            .cloudinaryUrl(request.getCloudinaryUrl()).annotatedUrl(annotated).createdAt(request.getCreatedAt()).finishedAt(request.getFinishedAt())
            .status(status(request)).errorMessage(request.getErrorMessage()).count(detections.size())
            .requiresConfirmation(detections.stream().anyMatch(d -> "NEEDS_CONFIRM".equals(d.getStatus()) || d.getComponents().stream().anyMatch(c -> "NEEDS_CONFIRM".equals(c.getStatus()))))
            .confidenceAvg((float) detections.stream().filter(d -> d.getConfidence() != null).mapToDouble(d -> d.getConfidence()).average().orElse(0))
            .analysisMode(request.getAnalysisMode() == null ? "bottle" : request.getAnalysisMode())
            .pipelineKey(ScanPipelines.recordedKey(request)).pipelineLabel(ScanPipelines.recordedLabel(request))
            .componentModelVersion(request.getComponentModelVersion())
            .componentCount(detections.stream().mapToInt(d -> d.getComponents().size()).sum()).detections(detections).build();
    }

    private static AiResponseDetailsDTO.ComponentDTO componentDetail(DetectionComponent c, java.util.Map<String,com.example.hauiTrash.dto.BottleAttributeDTO> attributes, boolean bottle,String analysisMode) {
        String value=c.getMaterial(),source=c.getMaterialSource(),reason=c.getMaterialUnknownReason(),status=c.getStatus();
        Float confidence=c.getMaterialConfidence();
        var attribute=attributes.get(c.getPartType()+"Material");
        if (bottle && attribute!=null && "HUMAN".equals(attribute.getSource())) {
            value="KNOWN".equals(attribute.getStatus())?attribute.getValue():"unknown";
            source="HUMAN";confidence=null;reason=null;
            status="KNOWN".equals(attribute.getStatus())?"CONFIRMED":"NEEDS_CONFIRM";
        } else if (bottle && "body".equals(c.getPartType()) && "unknown".equals(value)
                && attribute!=null && "KNOWN".equals(attribute.getStatus())) {
            value=attribute.getValue();confidence=attribute.getConfidence();source="WHOLE_OBJECT";reason=null;status="DETECTED";
        }
        if ("unknown".equals(value) && reason==null && "object_part_cascade".equals(analysisMode)
                && java.util.Set.of("body","label").contains(c.getPartType()) && !"HUMAN".equals(source)) reason="UNSUPPORTED_REGION";
        var material = MaterialCatalog.find(value);
        boolean uncertain = material == null || "NEEDS_CONFIRM".equals(status);
        String partName = switch(c.getPartType()) { case "cap" -> "Nắp chai"; case "body" -> "Thân/vỏ chai"; default -> "Nhãn dán"; };
        return AiResponseDetailsDTO.ComponentDTO.builder().id(c.getId()).partType(c.getPartType()).partName(partName)
            .material(value).materialName(material == null ? "Chưa xác định" : material.name())
            .materialSource(source).materialUnknownReason(reason)
            .predictedMaterial(c.getMaterial()).predictedMaterialConfidence(c.getMaterialConfidence())
            .detectionConfidence(c.getDetectionConfidence()).materialConfidence(confidence).status(status)
            .x1(c.getX1()).y1(c.getY1()).x2(c.getX2()).y2(c.getY2())
            .binName(uncertain ? "Cần kiểm tra vật liệu" : "Thu gom " + material.name().toLowerCase(Locale.ROOT))
            .action(uncertain ? "Kiểm tra trực tiếp vật liệu của bộ phận này trước khi phân loại." : material.guidance()).build();
    }

    public static RequestStatus status(AiRequest request) {
        return request.getStatus() != null ? request.getStatus() : request.getFinishedAt() != null ? RequestStatus.DONE : RequestStatus.UPLOADED;
    }
}
