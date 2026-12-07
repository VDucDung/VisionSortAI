"""One bottle crop, one ResNet50, five attribute predictions."""
MATERIALS = ("glass", "metal", "paper", "plastic")
HEADS = {
    "bodyMaterial": MATERIALS,
    "capPresence": ("absent", "present"),
    "capMaterial": MATERIALS,
    "labelPresence": ("absent", "present"),
    "labelMaterial": MATERIALS,
}


def unknown(status="UNKNOWN"):
    return {"value": "unknown", "confidence": None, "status": status,
            "source": "MODEL", "verified": False}


def decode(logits, model, threshold):
    """Never interpret untrained heads or confuse absence with occlusion."""
    import torch
    if not isinstance(logits, dict) or set(logits) != set(HEADS):
        raise ValueError("Expected the five ResNet50 attribute heads")
    trained = set(model.trained_heads)
    batch = next(iter(logits.values())).shape[0]
    predictions = [{} for _ in range(batch)]
    for name, classes in HEADS.items():
        values = logits[name]
        if tuple(values.shape) != (batch, len(classes)) or not torch.isfinite(values).all():
            raise ValueError("Invalid attribute logits")
        scores, indices = values.softmax(1).max(1)
        for row, score, index in zip(predictions, scores.tolist(), indices.tolist()):
            cutoff = model.thresholds.get(name, threshold)
            row[name] = (unknown("MODEL_UNAVAILABLE") if name not in trained else
                         {"value": classes[index] if score >= cutoff else "unknown",
                          "confidence": round(score, 5),
                          "status": "KNOWN" if score >= cutoff else "UNKNOWN",
                          "source": "MODEL", "verified": False})
    for row in predictions:
        for part in ("cap", "label"):
            presence = row[part + "Presence"]
            if presence["value"] == "absent" and presence["status"] == "KNOWN":
                row[part + "Material"] = {"value": "not_applicable", "confidence": None,
                                         "status": "NOT_APPLICABLE", "source": "MODEL", "verified": False}
            elif presence["value"] != "present" or presence["status"] != "KNOWN":
                row[part + "Material"] = unknown()
    return predictions
