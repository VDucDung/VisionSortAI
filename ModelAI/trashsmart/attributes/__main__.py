import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="ResNet50 bottle attributes from the HAUITRASH report")
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--source", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)
    train = sub.add_parser("train")
    train.add_argument("--data", type=Path, required=True)
    train.add_argument("--output", type=Path, required=True)
    train.add_argument("--initialization", type=Path, required=True)
    train.add_argument("--epochs", type=int, default=10)
    train.add_argument("--batch", type=int, default=8)
    train.add_argument("--threads", type=int, default=4)
    evaluate = sub.add_parser("evaluate")
    evaluate.add_argument("--data", type=Path, required=True)
    evaluate.add_argument("--checkpoint", type=Path, required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        from .data import prepare as export
        result = export(args.source, args.output)
        print(json.dumps({k: result[k] for k in ("splitCounts", "readiness", "readyForFiveHeadTraining")}, indent=2))
    elif args.command == "train":
        from .training import train as fit
        print(fit(args.data, args.output, args.initialization, args.epochs, args.batch, args.threads))
    else:
        from .training import evaluate as measure
        print(json.dumps(measure(args.data, args.checkpoint, args.output), indent=2))


if __name__ == "__main__":
    main()
