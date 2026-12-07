package com.example.hauiTrash.dto;

import lombok.Data;

import java.util.List;
import java.util.Map;

@Data
public class YoloPredictResponseDTO {
    private Integer requestId;
    private Integer imageWidth;
    private Integer imageHeight;
    private String imageUrl;
    private String annotatedUrl;
    private Map<String, Object> params;
    private Integer count;
    private Float confidenceAvg;
    private Boolean requiresConfirmation;
    private List<DetectionDTO> detections;
    private Integer componentsApiVersion;
    private String analysisMode;
    private String componentModelVersion;

    @Data
    public static class DetectionDTO {
        private Integer id;
        private String label;
        private String labelDisplay;
        private String objectLabel;
        private String objectSource;
        private String regionType;
        private Float objectConfidence;
        private Float confidence;
        private String materialUnknownReason;
        private String annotatedUrl;

        private Integer x1;
        private Integer y1;
        private Integer x2;
        private Integer y2;

        private String cropUrl;
        private Boolean needsConfirm;
        private String componentAnalysisStatus;
        private List<ComponentDTO> components;
        private Float detectorConfidence;
        private String objectStatus;
        private String attributeModelVersion;
        private Map<String, BottleAttributeDTO> attributes;
    }

    @Data
    public static class ComponentDTO {
        private String materialSource;
        private String materialUnknownReason;
        private String partType;
        private String material;
        private Float detectionConfidence;
        private Float materialConfidence;
        private Boolean needsConfirm;
        private Integer x1;
        private Integer y1;
        private Integer x2;
        private Integer y2;
    }
}
