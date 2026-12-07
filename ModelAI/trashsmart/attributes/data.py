"""Export reviewed bottle crops, never infer absence from missing part annotations."""
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from PIL import Image, ImageOps
from trashsmart.components.data import read_records, contained, box, split_for
from . import HEADS


def labels(bottle):
    result = {name: -1 for name in HEADS}
    for part, head in (("body", "bodyMaterial"), ("cap", "capMaterial"), ("label", "labelMaterial")):
        components = [c for c in bottle.get("components", []) if c.get("partType") == part]
        if part != "body" and components:
            result[part + "Presence"] = 1  # Reviewed visible part is positive evidence only.
        materials = {c.get("material") for c in components if c.get("materialVerified") is True
                     and str(c.get("verificationBasis", "")).strip()}
        if len(materials) == 1 and next(iter(materials)) in HEADS[head]:
            result[head] = HEADS[head].index(next(iter(materials)))
    # Explicit whole-bottle confirmations can supply absent labels. Exhaustive
    # visible-part geometry alone does not establish absence behind the bottle.
    for head, annotation in bottle.get("attributes", {}).items():
        if head not in HEADS or not isinstance(annotation, dict):
            raise ValueError("Invalid bottle attribute annotation")
        value = annotation.get("value")
        if annotation.get("verified") is True:
            if not str(annotation.get("basis", "")).strip() or value not in HEADS[head]:
                raise ValueError("Verified attributes require a valid value and evidence")
            explicit = HEADS[head].index(value)
            if result[head] != -1 and result[head] != explicit:
                raise ValueError("Conflicting verified bottle attributes")
            result[head] = explicit
    for part in ("cap", "label"):
        if result[part + "Presence"] != 1:
            if result[part + "Presence"] == 0 and result[part + "Material"] != -1:
                raise ValueError("Absent part has material evidence")
            result[part + "Material"] = -1
    return result


def prepare(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError("Choose a new export directory; existing datasets are preserved")
    records, groups, hashes, rows, counts = read_records(source), {}, {}, [], defaultdict(Counter)
    from trashsmart.components.intake import load_intake, check_record_intake
    intake = load_intake(source)
    names = set()
    pending = []
    for record in records:
        if record.get("annotationReviewed") is not True or record.get("exampleOnly"):
            continue
        check_record_intake(record, source, intake)
        if record["image"] in names:
            raise ValueError("Duplicate reviewed annotation record for the same image")
        names.add(record["image"])
        group = record.get("groupId")
        if not isinstance(group, str) or not group.strip():
            raise ValueError("Each reviewed record requires a physical bottle/product group")
        split = record.get("split") or split_for(group, "bottle-attributes-v1")
        if split not in {"train", "val", "test"} or groups.setdefault(group, split) != split:
            raise ValueError("Product group crosses dataset splits")
        path = contained(source, record["image"])
        with Image.open(path) as raw:
            image = ImageOps.exif_transpose(raw).convert("RGB")
            digest = hashlib.sha256(str(image.size).encode() + image.tobytes()).hexdigest()
            previous = hashes.setdefault(digest, (group, split))
            if previous != (group, split):
                raise ValueError("Duplicate image assigned to another product group or split")
            seen = set()
            for bottle in record.get("bottles", []):
                identity = str(bottle.get("id", ""))
                if not identity or identity in seen:
                    raise ValueError("Bottle IDs must be present and unique within the image")
                seen.add(identity)
                bbox = box(bottle["bbox"], *image.size)
                target = labels(bottle)
                if all(v == -1 for v in target.values()):
                    continue
                name = hashlib.sha256((record["image"] + ":" + identity).encode()).hexdigest()[:24] + ".png"
                rows.append({"image": "images/" + name, "groupId": group, "bottleId": identity,
                             "sourceImage": record["image"], "sourcePixelSha256": digest, "bbox": bbox,
                             "split": split, "targets": target})
                pending.append((image.crop(tuple(map(round, bbox))).copy(), name))
                for key, value in target.items():
                    if value >= 0:
                        counts[split + "/" + key][HEADS[key][value]] += 1
    if not rows:
        raise ValueError("No reviewed bottle attributes available")
    readiness = {}
    for head in HEADS:
        train = counts["train/" + head]
        readiness[head] = {"trainClasses": dict(train), "valClasses": dict(counts["val/" + head]),
                           "testClasses": dict(counts["test/" + head]),
                           "ready": len(train) >= 2 and bool(counts["val/" + head]) and bool(counts["test/" + head])}
    output.mkdir(parents=True)
    (output / "images").mkdir()
    for crop, name in pending:
        crop.save(output / "images" / name)
    manifest = {"schemaVersion": 1, "trainingScope": "bottle-attributes", "source": str(source),
                "classes": {k: list(v) for k, v in HEADS.items()}, "records": rows, "readiness": readiness,
                "splitCounts": dict(Counter(r["split"] for r in rows)),
                "readyForFiveHeadTraining": all(r["ready"] for r in readiness.values()),
                "absencePolicy": "Only explicit verified presence attributes may establish absence."}
    (output / "dataset.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def load_manifest(directory):
    directory = Path(directory).resolve()
    result = json.loads((directory / "dataset.json").read_text(encoding="utf-8"))
    if result.get("trainingScope") != "bottle-attributes" or result.get("classes") != {k: list(v) for k, v in HEADS.items()}:
        raise ValueError("Incompatible bottle attribute dataset")
    groups, hashes = {}, {}
    for row in result["records"]:
        contained(directory, row["image"])
        if row["split"] not in {"train", "val", "test"} or groups.setdefault(row["groupId"], row["split"]) != row["split"]:
            raise ValueError("Group leakage in dataset")
        if hashes.setdefault(row["sourcePixelSha256"], row["split"]) != row["split"]:
            raise ValueError("Image leakage in dataset")
        if set(row["targets"]) != set(HEADS) or any(type(v) is not int or v < -1 or v >= len(HEADS[k]) for k, v in row["targets"].items()):
            raise ValueError("Invalid attribute targets")
    return result
