package com.example.hauiTrash.controller;

import com.example.hauiTrash.dto.AiResponseDetailsDTO;
import com.example.hauiTrash.dto.DetailedAnalysisDTO;
import com.example.hauiTrash.service.*;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import java.time.LocalDate;

@RestController
@RequestMapping("/api/v1/scans")
@RequiredArgsConstructor
public class ScanController {
    private final ScanService scans;
    private final ScanQueryService queries;
    private final DetailedAnalysisService detailed;
    @PostMapping(consumes = "multipart/form-data")
    public AiResponseDetailsDTO create(@RequestParam("file") MultipartFile file,
            @RequestParam(value="pipeline",required=false) String pipeline) { return scans.create(file,pipeline); }
    @GetMapping("/{id}")
    public AiResponseDetailsDTO detail(@PathVariable Integer id) { return scans.detail(id); }
    @PostMapping("/{id}/retry")
    public AiResponseDetailsDTO retry(@PathVariable Integer id) { return scans.predict(id); }
    @PostMapping("/{id}/detailed")
    public DetailedAnalysisDTO detailed(@PathVariable Integer id) {
        scans.detail(id); // Preserve owner checks for the retired route.
        throw new org.springframework.web.server.ResponseStatusException(org.springframework.http.HttpStatus.GONE,
            "Chi tiết nằm trong kết quả quét. Hệ thống dùng một luồng YOLO11s và ResNet50.");
    }
    @PatchMapping("/{id}/attributes/{detectionId}")
    public AiResponseDetailsDTO confirm(@PathVariable Integer id, @PathVariable Integer detectionId,
            @RequestBody AttributeConfirmation body) { return scans.confirm(id, detectionId, body.attributes(), body.isBottle(), body.verificationBasis(),body.trainingConsent(),body.regionsCorrect()); }
    public record AttributeConfirmation(java.util.Map<String, String> attributes, Boolean isBottle, String verificationBasis,Boolean trainingConsent,Boolean regionsCorrect) {}
    @GetMapping
    public ScanQueryService.PageResult<ScanQueryService.ScanSummary> history(
        @RequestParam(defaultValue = "0") int page, @RequestParam(defaultValue = "12") int size,
        @RequestParam(required = false) String q, @RequestParam(required = false) String material,
        @RequestParam(required = false) LocalDate from, @RequestParam(required = false) LocalDate to) {
        return queries.history(false, page, size, q, material, from, to);
    }
}
