package com.example.hauiTrash;

import com.example.hauiTrash.dto.*;
import com.example.hauiTrash.entity.*;
import com.example.hauiTrash.mapper.*;
import org.junit.jupiter.api.Test;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;

class RegionCascadeContractTest {
    private YoloPredictResponseDTO fixture() {
        var attrs=new LinkedHashMap<String,BottleAttributeDTO>();
        for(var key:List.of("bodyMaterial","capPresence","capMaterial","labelPresence","labelMaterial"))
            attrs.put(key,new BottleAttributeDTO("unknown",null,"UNKNOWN","MODEL",false));
        attrs.put("bodyMaterial",new BottleAttributeDTO("metal",.91f,"KNOWN","MODEL",false));
        var d=new YoloPredictResponseDTO.DetectionDTO();
        d.setLabel("metal");d.setLabelDisplay("Lon · kim loại");d.setConfidence(.91f);
        d.setObjectLabel("can");d.setObjectConfidence(.93f);d.setObjectStatus("NOT_BOTTLE");
        d.setX1(0);d.setY1(0);d.setX2(100);d.setY2(150);
        d.setAttributes(attrs);d.setAttributeModelVersion("resnet50-regions-v1");d.setDetectorConfidence(.95f);
        d.setComponentAnalysisStatus("COMPLETED");d.setComponents(List.of());d.setNeedsConfirm(false);
        var result=new YoloPredictResponseDTO();result.setDetections(List.of(d));result.setAnalysisMode("object_part_cascade");
        result.setComponentsApiVersion(1);result.setComponentModelVersion("resnet50-regions-v1");
        return result;
    }
    @Test void semanticClassIsPreservedSeparatelyFromMaterialAndNonBottleHasNoBottleGuidance() {
        var request=AiRequest.builder().detections(new ArrayList<>()).build();
        new ScanPredictionMapper().apply(request,fixture());
        var result=new ScanResponseMapper().toDetail(request);
        assertEquals("object_part_cascade",result.getAnalysisMode());
        var d=result.getDetections().get(0);
        assertEquals("can",d.getObjectLabel());assertEquals("metal",d.getLabel());
        assertEquals("Lon · kim loại",d.getLabelDisplay());assertEquals(.93f,d.getObjectConfidence());
        assertEquals("DETECTED",d.getStatus());assertNull(d.getGuidance());
    }
    @Test void invalidClassifierConfidenceIsRejected() {
        var result=fixture();result.getDetections().get(0).setObjectConfidence(Float.NaN);
        assertThrows(IllegalStateException.class,()->new ScanPredictionMapper().apply(AiRequest.builder().detections(new ArrayList<>()).build(),result));
    }
    @Test void localizedPartKeepsYoloIdentityAndDoesNotInventMaterial() {
        var result=fixture();var d=result.getDetections().get(0);
        d.setObjectLabel("label");d.setRegionType("label");d.setObjectSource("YOLO11s");d.setObjectConfidence(.95f);
        d.setLabel("unknown");d.setLabelDisplay("Nhãn dán · chưa rõ vật liệu");d.setConfidence(.62f);
        d.setMaterialUnknownReason("UNSUPPORTED_REGION");
        d.getAttributes().put("bodyMaterial",new BottleAttributeDTO("unknown",null,"UNKNOWN","MODEL",false));
        var request=AiRequest.builder().detections(new ArrayList<>()).build();
        new ScanPredictionMapper().apply(request,result);
        var response=new ScanResponseMapper().toDetail(request).getDetections().get(0);
        assertEquals("YOLO11s",response.getObjectSource());assertEquals("label",response.getObjectLabel());
        assertEquals("unknown",response.getLabel());assertEquals("UNSUPPORTED_REGION",response.getMaterialUnknownReason());
    }
    @Test void bodyHistoryUsesWholeBottleMaterialWhileLabelRemainsUnsupported() {
        var result=fixture();var d=result.getDetections().get(0);
        d.setObjectLabel("bottle");d.setObjectStatus("BOTTLE");d.setLabelDisplay("Chai · kim loại");
        var body=new YoloPredictResponseDTO.ComponentDTO();
        body.setPartType("body");body.setMaterial("unknown");body.setDetectionConfidence(.95f);body.setMaterialConfidence(.62f);
        body.setX1(0);body.setY1(20);body.setX2(100);body.setY2(150);
        var label=new YoloPredictResponseDTO.ComponentDTO();
        label.setPartType("label");label.setMaterial("unknown");label.setDetectionConfidence(.9f);label.setMaterialConfidence(.62f);
        label.setX1(5);label.setY1(50);label.setX2(95);label.setY2(100);
        label.setMaterialUnknownReason("UNSUPPORTED_REGION");
        d.setComponents(List.of(body,label));
        var request=AiRequest.builder().detections(new ArrayList<>()).build();
        new ScanPredictionMapper().apply(request,result);
        var mapped=new ScanResponseMapper().toDetail(request).getDetections().get(0);
        assertEquals("metal",mapped.getComponents().get(0).getMaterial());
        assertEquals(.91f,mapped.getComponents().get(0).getMaterialConfidence());
        assertEquals("WHOLE_OBJECT",mapped.getComponents().get(0).getMaterialSource());
        assertEquals("unknown",request.getDetections().get(0).getComponents().get(0).getMaterial());
        assertEquals("UNSUPPORTED_REGION",mapped.getComponents().get(1).getMaterialUnknownReason());
        var values=new LinkedHashMap<>(com.example.hauiTrash.service.BottleAttributes.decode(request.getDetections().get(0).getAttributesJson()));
        values.put("bodyMaterial",new BottleAttributeDTO("glass",null,"KNOWN","HUMAN",true));
        request.getDetections().get(0).setConfirmedAttributesJson(com.example.hauiTrash.service.BottleAttributes.encode(values));
        request.getDetections().get(0).setObjectStatus("CONFIRMED_BOTTLE");
        mapped=new ScanResponseMapper().toDetail(request).getDetections().get(0);
        assertEquals("Chai · thủy tinh",mapped.getLabelDisplay());
        assertEquals("glass",mapped.getComponents().get(0).getMaterial());
        assertEquals("HUMAN",mapped.getComponents().get(0).getMaterialSource());
        assertNull(mapped.getComponents().get(0).getMaterialConfidence());
    }
}
