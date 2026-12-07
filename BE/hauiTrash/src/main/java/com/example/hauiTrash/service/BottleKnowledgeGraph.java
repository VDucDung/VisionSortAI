package com.example.hauiTrash.service;

import com.example.hauiTrash.dto.BottleAttributeDTO;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.*;
import org.springframework.core.io.ClassPathResource;

/** Traverse material -> collection route -> required condition, retaining evidence. */
public final class BottleKnowledgeGraph {
    private BottleKnowledgeGraph() {}
    private static final JsonNode GRAPH = load();
    private static JsonNode load() {
        try (var input = new ClassPathResource("bottle-knowledge.json").getInputStream()) { return new ObjectMapper().readTree(input); }
        catch (Exception e) { throw new IllegalStateException("Missing bottle knowledge graph", e); }
    }
    public static Map<String, Object> recommend(Map<String, BottleAttributeDTO> attributes, String objectStatus) {
        List<String> missing = new ArrayList<>(); List<Map<String, Object>> facts = new ArrayList<>();
        List<List<String>> paths = new ArrayList<>();
        List<List<String>> triples = new ArrayList<>();
        List<String> routes = new ArrayList<>();
        boolean bottle = Set.of("BOTTLE", "CONFIRMED_BOTTLE").contains(Objects.toString(objectStatus, ""));
        if (!bottle) missing.add("Xác nhận vùng nhận diện là chai.");
        var names = Map.of("bodyMaterial", "vật liệu thân chai", "capPresence", "chai có nắp hay không",
                           "capMaterial", "vật liệu nắp", "labelPresence", "chai có nhãn hay không", "labelMaterial", "vật liệu nhãn");
        for (String key : BottleAttributes.KEYS) {
            var value = attributes.get(key);
            if (value == null || !Set.of("KNOWN", "NOT_APPLICABLE").contains(value.getStatus())) {
                missing.add("Kiểm tra " + names.get(key) + "."); continue;
            }
            if (!bottle || "NOT_APPLICABLE".equals(value.getStatus())) continue;
            facts.add(Map.of("attribute", key, "value", value.getValue(), "source", Objects.toString(value.getSource(), "UNKNOWN"),
                             "verified", Boolean.TRUE.equals(value.getVerified())));
            if (key.endsWith("Presence")) {
                triples.add(List.of("bottle", key, value.getValue()));
                continue;
            }
            if (!key.endsWith("Material")) continue;
            String part = key.substring(0, key.length() - "Material".length());
            triples.add(List.of("bottle", "hasPart", part));
            triples.add(List.of(part, "hasMaterial", value.getValue()));
            for (var edge : GRAPH.get("edges")) {
                if (!edge.get(0).asText().equals(value.getValue()) || !edge.get(1).asText().equals("hasCollectionRoute")) continue;
                for (var condition : GRAPH.get("edges")) {
                    if (condition.get(0).equals(edge.get(2)) && condition.get(1).asText().equals("requires")) {
                        paths.add(List.of("bottle", key, value.getValue(), "hasCollectionRoute", edge.get(2).asText(), "requires", condition.get(2).asText()));
                        triples.add(List.of(value.getValue(), "hasCollectionRoute", edge.get(2).asText()));
                        triples.add(List.of(edge.get(2).asText(), "requires", condition.get(2).asText()));
                        var material = MaterialCatalog.find(value.getValue());
                        if (material != null) routes.add("Hướng thu gom cần đối chiếu cho " + names.get(key) + ": nhóm " + material.name().toLowerCase(Locale.ROOT) + ". Chỉ tách nắp hoặc nhãn khi nơi tiếp nhận yêu cầu.");
                    }
                }
            }
        }
        List<String> steps = new ArrayList<>(missing);
        steps.addAll(routes);
        steps.add("Đối chiếu vật liệu và yêu cầu chuẩn bị với điểm thu gom. Chưa xác nhận điều kiện tiếp nhận tại địa phương.");
        return Map.of("status", missing.isEmpty() ? "CONDITIONAL" : "NEEDS_INFORMATION", "steps", steps,
                      "facts", facts, "paths", paths, "triples", triples, "condition", GRAPH.get("condition").asText(),
                      "source", GRAPH.get("source").asText(), "graphVersion", GRAPH.get("version").asText());
    }
}
