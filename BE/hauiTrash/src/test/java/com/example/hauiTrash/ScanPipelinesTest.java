package com.example.hauiTrash;

import com.example.hauiTrash.entity.AiRequest;
import com.example.hauiTrash.service.ScanPipelines;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class ScanPipelinesTest {
    @Test void historicalMaterialScansDoNotClaimAnUnrecordedDetectorVersion() {
        var request=AiRequest.builder().analysisMode("bottle_attributes").build();
        assertNull(ScanPipelines.recordedKey(request));
        assertFalse(ScanPipelines.recordedLabel(request).contains("YOLO11n"));
        assertEquals("legacy",ScanPipelines.effective(request));
    }
    @Test void recordedSelectionsAndHistoricalRegionResultsRemainIdentifiable() {
        var request=AiRequest.builder().pipelineKey("legacy").build();
        assertEquals("legacy",ScanPipelines.recordedKey(request));
        assertTrue(ScanPipelines.recordedLabel(request).contains("YOLO11n"));
        request.setPipelineKey(null);
        request.setAnalysisMode("object_part_cascade");
        assertEquals("regions",ScanPipelines.recordedKey(request));
    }
}
