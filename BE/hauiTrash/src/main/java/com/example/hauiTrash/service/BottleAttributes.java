package com.example.hauiTrash.service;

import com.example.hauiTrash.dto.BottleAttributeDTO;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.*;

/** Wire validation and lossless persistence of model predictions and human confirmations. */
public final class BottleAttributes {
    private BottleAttributes() {}
    public static final List<String> KEYS = List.of("bodyMaterial", "capPresence", "capMaterial", "labelPresence", "labelMaterial");
    private static final Set<String> MATERIALS = Set.of("glass", "metal", "paper", "plastic");
    private static final ObjectMapper JSON = new ObjectMapper();

    public static void validate(Map<String, BottleAttributeDTO> values, boolean model) {
        if (values == null || !values.keySet().equals(new HashSet<>(KEYS)))
            throw new IllegalArgumentException("Expected five bottle attributes");
        for (var entry : values.entrySet()) {
            var a = entry.getValue();
            if (a == null || a.getValue() == null || a.getStatus() == null) throw new IllegalArgumentException("Missing attribute value");
            if (!Set.of("KNOWN", "UNKNOWN", "MODEL_UNAVAILABLE", "NOT_APPLICABLE").contains(a.getStatus()))
                throw new IllegalArgumentException("Invalid attribute state");
            if (a.getConfidence() != null && (!Float.isFinite(a.getConfidence()) || a.getConfidence() < 0 || a.getConfidence() > 1))
                throw new IllegalArgumentException("Invalid attribute confidence");
            if (model && (!"MODEL".equals(a.getSource()) || !Boolean.FALSE.equals(a.getVerified())))
                throw new IllegalArgumentException("AI cannot claim human verification");
            if ("KNOWN".equals(a.getStatus())) {
                var valid = entry.getKey().endsWith("Presence") ? Set.of("present", "absent") : MATERIALS;
                if (!valid.contains(a.getValue()) || (model && a.getConfidence() == null)) throw new IllegalArgumentException("Invalid known attribute");
            } else if ("NOT_APPLICABLE".equals(a.getStatus())) {
                if (!Set.of("capMaterial", "labelMaterial").contains(entry.getKey()) || !"not_applicable".equals(a.getValue()))
                    throw new IllegalArgumentException("Invalid inapplicable attribute");
            } else if (!"unknown".equals(a.getValue())) throw new IllegalArgumentException("Unknown state requires unknown value");
        }
        for (var part : List.of("cap", "label")) {
            var presence = values.get(part + "Presence"); var material = values.get(part + "Material");
            if ("absent".equals(presence.getValue()) && !"NOT_APPLICABLE".equals(material.getStatus()))
                throw new IllegalArgumentException("Absent part requires inapplicable material");
            if (!"absent".equals(presence.getValue()) && "NOT_APPLICABLE".equals(material.getStatus()))
                throw new IllegalArgumentException("Material inapplicable only for absent parts");
            if (!"present".equals(presence.getValue()) && "KNOWN".equals(material.getStatus()))
                throw new IllegalArgumentException("Material requires confirmed presence");
        }
    }

    public static String encode(Map<String, BottleAttributeDTO> values) {
        try { return JSON.writeValueAsString(values); }
        catch (Exception e) { throw new IllegalArgumentException("Cannot store bottle attributes", e); }
    }
    public static Map<String, BottleAttributeDTO> decode(String data) {
        if (data == null || data.isBlank()) return Map.of();
        try { return JSON.readValue(data, new TypeReference<LinkedHashMap<String, BottleAttributeDTO>>() {}); }
        catch (Exception e) { throw new IllegalStateException("Invalid stored bottle attributes", e); }
    }
    public static Map<String, BottleAttributeDTO> effective(String predictions, String confirmations) {
        var result = new LinkedHashMap<>(decode(predictions)); result.putAll(decode(confirmations)); return result;
    }
}
