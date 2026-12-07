"""Portable, auditable YOLO11s training. Does not publish weights automatically."""
import argparse
import hashlib
import json
import math
import shutil
import os
import tempfile
import time
import zipfile
from collections import Counter
from pathlib import Path

CLASSES = ["glass", "metal", "paper", "plastic"]


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def normalize_label(text):
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split()
        category = int(parts[0])
        values = [float(v) for v in parts[1:]]
        if not 0 <= category < 4 or any(not math.isfinite(v) or not 0 <= v <= 1 for v in values):
            raise ValueError("Invalid annotation class or coordinates")
        if len(values) == 4:
            x, y, w, h = values
        elif len(values) >= 6 and len(values) % 2 == 0:
            xs, ys = values[::2], values[1::2]
            x, y = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            w, h = max(xs) - min(xs), max(ys) - min(ys)
        else:
            raise ValueError("Invalid box/polygon annotation")
        if w <= 0 or h <= 0 or x-w/2 < -1e-5 or y-h/2 < -1e-5 or x+w/2 > 1+1e-5 or y+h/2 > 1+1e-5:
            raise ValueError("Annotation extends beyond the image")
        rows.append(f"{category} {x:.10g} {y:.10g} {w:.10g} {h:.10g}")
    return "\n".join(rows) + ("\n" if rows else "")


def prepare(source, output, baseline):
    from PIL import Image
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists() or source == output or source in output.parents or output in source.parents:
        raise ValueError("Use a new separate output directory")
    # This source is the four-class annotated HAUI dataset, not a folder of image-level labels.
    import yaml
    config = yaml.safe_load((source / "data.yaml").read_text(encoding="utf-8-sig"))
    names = config["names"]
    if isinstance(names, dict):
        names = [names[i] for i in range(len(names))]
    if [str(v).lower() for v in names] != CLASSES:
        raise ValueError("Source class order differs from glass, metal, paper, plastic")
    records, counts, pixels, duplicates = [], {}, {}, []
    for split in ("train", "valid", "test"):
        images = sorted(p for p in (source/split/"images").iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"})
        if not images or len({p.stem for p in images}) != len(images):
            raise ValueError("Empty split or ambiguous image stems")
        classes = Counter()
        for image in images:
            with Image.open(image) as im:
                rgb = im.convert("RGB")
                pixel_hash = hashlib.sha256(str(rgb.size).encode()+rgb.tobytes()).hexdigest()
            if pixel_hash in pixels and pixels[pixel_hash][0] != split:
                duplicates.append([pixels[pixel_hash], [split, image.name]])
            pixels[pixel_hash] = (split, image.name)
            label_path = source/split/"labels"/(image.stem+".txt")
            text = normalize_label(label_path.read_text(encoding="utf-8-sig"))
            classes.update(int(row.split()[0]) for row in text.splitlines())
            records.append(dict(split=split, image=image.name, sourceImageSha256=sha256(image),
                                sourceLabelSha256=sha256(label_path), labelSha256=hashlib.sha256(text.encode()).hexdigest(),
                                pixelSha256=pixel_hash, label=text))
        counts[split] = dict(images=len(images), objects=sum(classes.values()),
                             classObjects={CLASSES[k]: classes[k] for k in range(4)})
        if set(classes) != set(range(4)):
            raise ValueError("Every split must contain all four classes")
    if duplicates:
        raise ValueError(f"Exact decoded-pixel leakage between splits: {duplicates[:5]}")
    output.mkdir(parents=True)
    for rec in records:
        image = output/"dataset"/rec["split"]/"images"/rec["image"]
        label = output/"dataset"/rec["split"]/"labels"/(Path(rec["image"]).stem+".txt")
        image.parent.mkdir(parents=True, exist_ok=True)
        label.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source/rec["split"]/"images"/rec["image"], image)
        label.write_text(rec.pop("label"), encoding="utf-8", newline="\n")
    write_json(output/"dataset"/"data.yaml", dict(train="train/images", val="valid/images", test="test/images", nc=4, names=CLASSES))
    manifest = dict(source=str(source), sourceYamlSha256=sha256(source/"data.yaml"), classes=CLASSES,
                    counts=counts, records=records, exactPixelCrossSplitDuplicates=duplicates,
                    splitPolicy="Original train/valid/test retained. Historical test exposure and near-scene pairs remain limitations; not a fresh external test.",
                    scope="Four broad waste material groups, not four bottle types and not cap/label ground truth.",
                    annotationPolicy="Class IDs retained. Polygons converted to enclosing detection boxes. Source untouched.")
    write_json(output/"dataset-manifest.json", manifest)
    shutil.copy2(baseline, output/"baseline-yolo11n.pt")
    shutil.copy2(__file__, output/"yolo11s_workflow.py")
    return manifest


def verify_data(root):
    manifest = json.loads((root/"dataset-manifest.json").read_text(encoding="utf-8"))
    for rec in manifest["records"]:
        if sha256(root/"dataset"/rec["split"]/"images"/rec["image"]) != rec["sourceImageSha256"]:
            raise ValueError("Frozen dataset image changed")
        if sha256(root/"dataset"/rec["split"]/"labels"/(Path(rec["image"]).stem+".txt")) != rec["labelSha256"]:
            raise ValueError("Frozen dataset label changed")
    config = dict(path=(root/"dataset").as_posix(), train="train/images", val="valid/images", test="test/images", nc=4, names=CLASSES)
    write_json(root/"dataset"/"runtime.yaml", config)
    return manifest


def metrics_dict(metrics, localization=False):
    box = metrics.box
    values = dict(precision=float(box.mp), recall=float(box.mr), map50=float(box.map50), map50_95=float(box.map))
    values["f1AtReportedOperatingPoints"] = 2*values["precision"]*values["recall"]/max(values["precision"]+values["recall"], 1e-12)
    if any(not math.isfinite(v) or not 0 <= v <= 1 for v in values.values()):
        raise ValueError("Invalid evaluation metrics")
    values["perClass"] = [dict(classId=int(i), className="item" if localization else metrics.names[int(i)], precision=float(p), recall=float(r),
                               map50=float(a50), map50_95=float(ap))
                          for i,p,r,a50,ap in zip(box.ap_class_index, box.p, box.r, box.ap50, box.ap)]
    values["speedMsPerImage"] = {k: float(v) for k,v in metrics.speed.items()}
    return values


def train(root, output, epochs=100, batch=16, device="0", resume=None):
    import platform
    import torch
    import ultralytics
    from ultralytics import YOLO
    root, output = Path(root).resolve(), Path(output).resolve()
    if device != "cpu" and not torch.cuda.is_available():
        raise RuntimeError("No CUDA GPU. Select a free T4 runtime before training; CPU requires explicit --device cpu.")
    manifest = verify_data(root)
    output.mkdir(parents=True, exist_ok=True)
    protocol_path = output/"protocol.json"
    settings = dict(epochs=epochs, batch=batch, imgsz=640, seed=42, single_cls=False,
                    optimizer="AdamW", lr0=0.001, lrf=0.01, patience=20, workers=2 if device != "cpu" else 0,
                    deterministic=True, cos_lr=True, warmup_epochs=3, close_mosaic=10,
                    mosaic=0.5, mixup=0.0, copy_paste=0.0, cache=False, save=True, save_period=5,
                    plots=True, amp=device != "cpu", device=device)
    if resume:
        protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
        if protocol["datasetManifestSha256"] != sha256(root/"dataset-manifest.json") or protocol["settings"] != settings:
            raise ValueError("Resume protocol differs from original data or settings")
        model = YOLO(str(resume))
    else:
        if protocol_path.exists():
            raise FileExistsError("Use --resume to continue the existing experiment")
        model = YOLO("yolo11s.pt")
        architecture = model.model.yaml
        if architecture.get("scale") != "s" or "yolo11" not in str(architecture.get("yaml_file", "")):
            raise ValueError("Pretrained model is not YOLO11s")
        protocol = dict(status="training", architecture="YOLO11s", classifier="ResNet50 unchanged",
                        datasetManifestSha256=sha256(root/"dataset-manifest.json"), counts=manifest["counts"], classes=CLASSES,
                        baselineSha256=sha256(root/"baseline-yolo11n.pt"), pretrainedSha256=sha256(model.ckpt_path),
                        settings=settings, environment=dict(python=platform.python_version(), torch=torch.__version__,
                        ultralytics=ultralytics.__version__, device=torch.cuda.get_device_name(0) if device != "cpu" else platform.processor()),
                        selection="Best validation mAP50-95 only. Test is evaluated once after checkpoint selection.",
                        baseline="Legacy YOLO11n trained on the historical split as one class. Localization comparison only, not a matched multiclass architecture ablation.")
        write_json(protocol_path, protocol)
    started = time.time()
    progress = {"status": "starting", "epoch": 0, "completedEpochs": 0, "batch": 0,
                "maximumEpochs": epochs, "device": device, "pid": os.getpid()}
    last_update = [0.0]
    def save_progress(trainer, *, completed=False, force=False):
        if not force and time.time()-last_update[0] < 30:
            return
        last_update[0] = time.time()
        progress.update(status="training", epoch=trainer.epoch+1,
                        batchesPerEpoch=len(trainer.train_loader), elapsedSeconds=time.time()-started,
                        cpuThreads=torch.get_num_threads(), saveDir=str(trainer.save_dir))
        if completed:
            progress["completedEpochs"] = trainer.epoch+1
            progress["validationMetrics"] = {k: float(v) for k,v in trainer.metrics.items()
                                             if isinstance(v,(int,float)) and math.isfinite(v)}
        write_json(output/"progress.json", progress)
    def epoch_start(trainer):
        progress["batch"] = 0
        save_progress(trainer, force=True)
    def batch_end(trainer):
        progress["batch"] += 1
        save_progress(trainer)
    model.add_callback("on_train_epoch_start", epoch_start)
    model.add_callback("on_train_batch_end", batch_end)
    model.add_callback("on_fit_epoch_end", lambda trainer: save_progress(trainer, completed=True, force=True))
    if device == "cpu":
        cpu_threads = int(os.getenv("YOLO_CPU_THREADS", "4"))
        if cpu_threads < 1:
            raise ValueError("YOLO_CPU_THREADS must be positive")
        model.add_callback("on_pretrain_routine_end", lambda trainer: torch.set_num_threads(cpu_threads))
    try:
        if resume:
            model.train(resume=True, device=device)
        else:
            model.train(data=str(root/"dataset"/"runtime.yaml"), project=str(output), name="training", exist_ok=False, **settings)
        best = Path(model.trainer.save_dir)/"weights"/"best.pt"
        candidate = YOLO(str(best))
        report = dict(architecture="YOLO11s", checkpointSha256=sha256(best), datasetManifestSha256=protocol["datasetManifestSha256"],
                      scope=manifest["scope"], limitations=manifest["splitPolicy"], results={})
        for split in ("val", "test"):
            common = dict(data=str(root/"dataset"/"runtime.yaml"), split=split, imgsz=640, batch=batch, device=device,
                          conf=0.001, iou=0.7, augment=False, plots=True, project=str(output/"evaluation"), exist_ok=False)
            report["results"][split] = metrics_dict(candidate.val(name=f"yolo11s-{split}-multiclass", single_cls=False, **common))
            report["results"][split+"LocalizationOnly"] = metrics_dict(candidate.val(name=f"yolo11s-{split}-localization", single_cls=True, **common), localization=True)
            baseline = YOLO(str(root/"baseline-yolo11n.pt"))
            report["results"][split+"LegacyYOLO11nLocalizationOnly"] = metrics_dict(baseline.val(name=f"legacy-yolo11n-{split}-localization", single_cls=True, **common), localization=True)
        shutil.copy2(best, output/"yolo11s-waste.pt")
        write_json(output/"evaluation.json", report)
        protocol.update(status="complete", elapsedSecondsThisSession=time.time()-started, checkpointSha256=sha256(best))
        write_json(protocol_path, protocol)
        progress.update(status="complete", elapsedSeconds=time.time()-started)
        write_json(output/"progress.json", progress)
        with zipfile.ZipFile(output/"yolo11s-results.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            for file in output.rglob("*"):
                if file.is_file() and file.name != "yolo11s-results.zip" and file.suffix not in {".pt", ".cache"}:
                    archive.write(file, file.relative_to(output))
            archive.write(output/"yolo11s-waste.pt", "yolo11s-waste.pt")
        return report
    except Exception as error:
        protocol.update(status="interrupted", error=str(error), elapsedSecondsThisSession=time.time()-started)
        write_json(protocol_path, protocol)
        progress.update(status="interrupted", error=str(error), elapsedSeconds=time.time()-started)
        write_json(output/"progress.json", progress)
        raise


def install_release(results, bundle, destination):
    """Install only a completed, matching, actually-Small four-class experiment."""
    results, bundle, destination = Path(results).resolve(), Path(bundle).resolve(), Path(destination).resolve()
    protocol = json.loads((results/"protocol.json").read_text(encoding="utf-8"))
    report = json.loads((results/"evaluation.json").read_text(encoding="utf-8"))
    checkpoint = results/"yolo11s-waste.pt"
    digest = sha256(checkpoint)
    if (protocol.get("status") != "complete" or protocol.get("architecture") != "YOLO11s"
            or protocol.get("classes") != CLASSES or protocol.get("settings", {}).get("single_cls") is not False
            or protocol.get("datasetManifestSha256") != sha256(bundle/"dataset-manifest.json")
            or report.get("datasetManifestSha256") != protocol["datasetManifestSha256"]
            or report.get("checkpointSha256") != digest or protocol.get("checkpointSha256") != digest):
        raise ValueError("Incomplete or mismatched experiment. Active weights retained.")
    for split in ("val", "test"):
        values = report["results"][split]
        if any(not isinstance(values[k], (float,int)) or not math.isfinite(values[k]) or not 0 <= values[k] <= 1
               for k in ("map50", "map50_95", "precision", "recall")):
            raise ValueError("Invalid completed evaluation")
    from ultralytics import YOLO
    model = YOLO(str(checkpoint))
    architecture = model.model.yaml
    names = list(model.names.values()) if isinstance(model.names, dict) else list(model.names)
    if (architecture.get("scale") != "s" or "yolo11" not in str(architecture.get("yaml_file", ""))
            or [str(v).lower() for v in names] != CLASSES or destination.name == "best_new.pt"):
        raise ValueError("Actual architecture/classes are not the YOLO11s waste release, or legacy path selected")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        backup = destination.with_name(destination.stem+".backup-"+sha256(destination)[:12]+destination.suffix)
        if not backup.exists():
            shutil.copy2(destination, backup)
    fd, temp = tempfile.mkstemp(dir=destination.parent, suffix=".pt")
    os.close(fd)
    try:
        shutil.copy2(checkpoint, temp)
        if sha256(temp) != digest:
            raise ValueError("Checkpoint copy failed integrity check")
        os.replace(temp, destination)
    finally:
        if os.path.exists(temp):
            os.remove(temp)
    write_json(destination.with_suffix(".release.json"), dict(architecture="YOLO11s", classes=CLASSES,
               checkpointSha256=digest, datasetManifestSha256=protocol["datasetManifestSha256"],
               evaluation=report["results"], classifier="ResNet50 unchanged", bottleAttributeTrainingComplete=False))
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--source", type=Path, required=True)
    prep.add_argument("--output", type=Path, required=True)
    prep.add_argument("--baseline", type=Path, required=True)
    run = sub.add_parser("train")
    run.add_argument("--bundle", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--epochs", type=int, default=100)
    run.add_argument("--batch", type=int, default=16)
    run.add_argument("--device", default="0")
    run.add_argument("--resume", type=Path)
    install = sub.add_parser("install")
    install.add_argument("--results", type=Path, required=True)
    install.add_argument("--bundle", type=Path, required=True)
    install.add_argument("--destination", type=Path, default=Path("trashsmart/models/yolo11s-waste.pt"))
    args = parser.parse_args()
    if args.command == "prepare":
        result = prepare(args.source, args.output, args.baseline)
        print(json.dumps(result["counts"], indent=2))
    elif args.command == "train":
        train(args.bundle, args.output, args.epochs, args.batch, args.device, args.resume)
    else:
        print(install_release(args.results, args.bundle, args.destination))


if __name__ == "__main__":
    main()
