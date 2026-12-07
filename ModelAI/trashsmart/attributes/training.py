"""Train/evaluate five heads on verified labels, masking unknown/not applicable."""
import hashlib
import json
from pathlib import Path
import torch
from torch import nn
from torch.utils.data import Dataset, DataLoader
from PIL import Image
from trashsmart.shared.preprocessing import ResNetEvalTransform
from trashsmart.shared.model import load_resnet_checkpoint
from . import HEADS
from .data import load_manifest, contained
from .model import BottleResNet50


class Crops(Dataset):
    def __init__(self, root, manifest, split):
        self.root = Path(root)
        self.rows = [r for r in manifest["records"] if r["split"] == split]
        self.transform = ResNetEvalTransform()
    def __len__(self):
        return len(self.rows)
    def __getitem__(self, index):
        row = self.rows[index]
        with Image.open(contained(self.root, row["image"])) as image:
            return self.transform(image), {k: torch.tensor(v) for k, v in row["targets"].items()}


def masked_loss(outputs, targets):
    losses = []
    for head in HEADS:
        valid = targets[head] >= 0
        if valid.any():
            losses.append(nn.functional.cross_entropy(outputs[head][valid], targets[head][valid]))
    return torch.stack(losses).mean() if losses else None


def metrics(model, loader):
    matrices = {k: torch.zeros(len(v), len(v), dtype=torch.int64) for k, v in HEADS.items()}
    model.eval()
    with torch.inference_mode():
        for images, targets in loader:
            outputs = model(images)
            for key in HEADS:
                valid = targets[key] >= 0
                for actual, predicted in zip(targets[key][valid].tolist(), outputs[key][valid].argmax(1).tolist()):
                    matrices[key][actual, predicted] += 1
    result = {}
    for key, matrix in matrices.items():
        n = int(matrix.sum())
        tp = matrix.diag().float()
        denominator = matrix.sum(0) + matrix.sum(1)
        f1 = 2 * tp / denominator.clamp_min(1)
        result[key] = {"samples": n, "accuracy": float(tp.sum() / n) if n else None,
                       "macroF1": float(f1.mean()) if n else None, "classes": list(HEADS[key]),
                       "confusionMatrix": matrix.tolist()}
    return result


def train(data, output, initialization, epochs=10, batch=8, threads=4):
    if epochs < 1 or batch < 1 or threads < 1:
        raise ValueError("epochs, batch and threads must be positive")
    manifest = load_manifest(data)
    # Recompute eligibility from actual records, not a user-editable readiness flag.
    for key in HEADS:
        train_values = {r["targets"][key] for r in manifest["records"] if r["split"] == "train" and r["targets"][key] >= 0}
        if len(train_values) < 2 or any(not any(r["split"] == split and r["targets"][key] >= 0 for r in manifest["records"]) for split in ("val", "test")):
            raise ValueError(f"Insufficient verified train/val/test labels for {key}; collect/review attributes first")
    output = Path(output)
    if output.exists():
        raise ValueError("Training output exists; choose a new candidate directory")
    torch.manual_seed(42)
    torch.set_num_threads(threads)
    model = BottleResNet50()
    original = load_resnet_checkpoint(initialization, 4, torch.device("cpu"))
    model.backbone.load_state_dict(original.base_model.state_dict())
    for parameter in model.backbone.parameters():
        parameter.requires_grad = False
    optimizer = torch.optim.AdamW(model.heads.parameters(), lr=1e-3)
    train_loader = DataLoader(Crops(data, manifest, "train"), batch_size=batch, shuffle=True)
    val_loader = DataLoader(Crops(data, manifest, "val"), batch_size=batch)
    output.mkdir(parents=True)
    best, history = -1.0, []
    for epoch in range(epochs):
        model.train(); model.backbone.eval()
        for images, targets in train_loader:
            optimizer.zero_grad()
            loss = masked_loss(model(images), targets)
            if loss is not None:
                loss.backward(); optimizer.step()
        validation = metrics(model, val_loader)
        score = sum(v["macroF1"] for v in validation.values()) / len(HEADS)
        history.append({"epoch": epoch + 1, "validation": validation})
        if score > best:
            best = score
            checkpoint = {"architecture": model.architecture, "trainingScope": "bottle-attributes",
                          "classes": {k: list(v) for k, v in HEADS.items()}, "trainedHeads": list(HEADS),
                          "version": output.name, "thresholds": {k: .7 for k in HEADS},
                          "state_dict": model.state_dict(), "selectedOn": "validation-macroF1",
                          "datasetSha256": hashlib.sha256((Path(data) / "dataset.json").read_bytes()).hexdigest(),
                          "thresholdPolicy": "Initial 0.7, not calibrated; validate before deployment"}
            temporary = output / "best.pth.tmp"
            torch.save(checkpoint, temporary); temporary.replace(output / "best.pth")
        (output / "history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    # Candidates never replace API weights automatically.
    return output / "best.pth"


def evaluate(data, checkpoint, output, split="test", threads=4):
    manifest = load_manifest(data)
    if split not in {"val", "test"} or threads < 1:
        raise ValueError("Expected val/test split and positive thread count")
    torch.set_num_threads(threads)
    from .model import load_model
    model = load_model(checkpoint, "", torch.device("cpu"))
    payload = {"split": split, "checkpointSha256": hashlib.sha256(Path(checkpoint).read_bytes()).hexdigest(),
               "datasetSha256": hashlib.sha256((Path(data) / "dataset.json").read_bytes()).hexdigest(),
               "metrics": metrics(model, DataLoader(Crops(data, manifest, split), batch_size=8)),
               "scope": "Ground-truth bottle crops only, excludes YOLO localization errors and guidance quality"}
    Path(output).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload
