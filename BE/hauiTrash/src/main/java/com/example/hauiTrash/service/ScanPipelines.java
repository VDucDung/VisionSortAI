package com.example.hauiTrash.service;

import com.example.hauiTrash.entity.AiRequest;
import com.example.hauiTrash.exception.BadRequestException;
import java.util.*;

/** Stable routing keys, distinct from the analysis format returned by the AI. */
public final class ScanPipelines {
    private ScanPipelines() {}
    public static String normalize(String key) {
        String value=key==null || key.isBlank()?"legacy":key.trim().toLowerCase(Locale.ROOT);
        if (!Set.of("legacy","regions").contains(value)) throw new BadRequestException("Chế độ phân tích không hợp lệ");
        return value;
    }
    public static String effective(AiRequest request) {
        return request.getPipelineKey()==null && "object_part_cascade".equals(request.getAnalysisMode())
            ? "regions" : normalize(request.getPipelineKey());
    }
    public static String label(String key) {
        return "regions".equals(normalize(key))?"Luồng mới · YOLO11s + ResNet50 mới":"Luồng cũ · YOLO11n + ResNet50 cũ";
    }
    public static String recordedKey(AiRequest request) {
        return request.getPipelineKey()==null && !"object_part_cascade".equals(request.getAnalysisMode())
            ? null : effective(request);
    }
    public static String recordedLabel(AiRequest request) {
        String key=recordedKey(request);
        return key==null?"Lượt quét cũ · chưa lưu phiên bản mô hình":label(key);
    }
    public static List<Map<String,String>> options() {
        return List.of(Map.of("key","legacy","label",label("legacy")),Map.of("key","regions","label",label("regions")));
    }
}
