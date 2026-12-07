"""Resumable local YOLO11s job, with persistent logs and progress files."""
import ctypes
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("YOLO_CPU_THREADS", "4")
os.environ.setdefault("OMP_NUM_THREADS", os.environ["YOLO_CPU_THREADS"])
os.environ.setdefault("MKL_NUM_THREADS", os.environ["YOLO_CPU_THREADS"])

from trashsmart.yolo_training.yolo11s_workflow import train, write_json


def main():
    folder = ROOT/"outputs/yolo11s-20261130"
    output = folder/"cpu-experiment"
    job_path = folder/"cpu-job.json"
    protocol_path = output/"protocol.json"
    resume = output/"training/weights/last.pt"
    if protocol_path.exists():
        protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
        if protocol.get("status") == "complete":
            print("Experiment already complete. No training repeated.", flush=True)
            return
        if not resume.exists():
            raise RuntimeError("Existing run has no resumable checkpoint. Keep it for diagnosis and start a new output directory.")
    else:
        resume = None
    job = dict(pid=os.getpid(), status="starting", output=str(output), device="cpu", threads=4,
               batch=4, maximumEpochs=100, imageSize=640, resume=str(resume) if resume else None,
               startedAt=datetime.now(timezone.utc).isoformat(), reportModified=False,
               reason="Colab GPU usage quota reached. Local CPU fallback authorized in original request.")
    write_json(job_path, job)
    if os.name == "nt":
        # Only while this training process runs. Restore normal behavior in finally.
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        print(json.dumps(job), flush=True)
        job["status"] = "training"
        write_json(job_path, job)
        train(folder/"bundle", output, epochs=100, batch=4, device="cpu", resume=resume)
        job["status"] = "complete"
    except BaseException as error:
        job.update(status="interrupted", error=str(error))
        raise
    finally:
        job["updatedAt"] = datetime.now(timezone.utc).isoformat()
        write_json(job_path, job)
        if os.name == "nt":
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


if __name__ == "__main__":
    main()
