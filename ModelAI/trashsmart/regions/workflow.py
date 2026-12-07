"""Prepare, train sequentially on CPU, and report both models without auto-deployment."""
import argparse
import ctypes
import json
import os
import time
from pathlib import Path
from .data import prepare, verify, write, sha
from . import REGIONS, SCOPE


def train(data, output, pretrained, epochs=60, threads=4):
    import torch
    from ultralytics import YOLO
    from .training import train_classifier
    output=Path(output)
    if epochs<1 or threads<1:raise ValueError('Positive epochs and threads required')
    verify(data)
    torch.set_num_threads(threads)
    output.mkdir(parents=True,exist_ok=True)
    protocol=dict(status='training',scope=SCOPE,pid=os.getpid(),architecture='YOLO11s + ResNet50',
        datasetSha256=sha(Path(data)/'manifest.json'),detectorClasses=list(REGIONS),epochs=epochs,
        device='cpu',threads=threads,classifier='single shared ResNet50; semantic and material heads',
        autoActivated=False,reportModified=False)
    previous=output/'protocol.json'
    if previous.exists():
        old=json.loads(previous.read_text())
        if old['scope']!=SCOPE or old['datasetSha256']!=protocol['datasetSha256'] or old['epochs']!=epochs:
            raise ValueError('Existing experiment has a different data/configuration')
        if old['status']=='complete':return
        detector_folder=output/'detector'
        if detector_folder.exists() and not (detector_folder/'weights/last.pt').exists():
            raise ValueError('Existing detector run has no resumable checkpoint')
    write(output/'protocol.json',protocol)
    print(json.dumps(protocol),flush=True)
    if os.name=='nt':ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        classifier=train_classifier(data,output/'classifier',threads=threads)
        resume=output/'detector/weights/last.pt'
        model=YOLO(str(resume if resume.is_file() else pretrained))
        if model.model.yaml.get('scale')!='s':raise ValueError('Expected real YOLO11s pretrained weights')
        progress_state={}
        def progress(trainer):
            torch.set_num_threads(threads)
            progress_state.update(status='training-detector',epoch=trainer.epoch+1,maximumEpochs=epochs,
                completedEpochs=trainer.epoch,batch=0,batchesPerEpoch=len(trainer.train_loader),pid=os.getpid(),
                checkpoint=str(output/'detector/weights/last.pt'))
            write(output/'progress.json',progress_state)
        last_update=[0.]
        def batch_progress(trainer):
            progress_state['batch']=progress_state.get('batch',0)+1
            if time.monotonic()-last_update[0]>=30:
                write(output/'progress.json',progress_state);last_update[0]=time.monotonic()
        def epoch_complete(trainer):
            progress_state.update(completedEpochs=trainer.epoch+1,validationMetrics={k:float(v) for k,v in trainer.metrics.items()})
            write(output/'progress.json',progress_state)
        model.add_callback('on_train_epoch_start',progress)
        model.add_callback('on_train_batch_end',batch_progress)
        model.add_callback('on_fit_epoch_end',epoch_complete)
        detector_complete=output/'detector-training-complete.json'
        if detector_complete.is_file():
            saved=json.loads(detector_complete.read_text())
            if saved['bestSha256']!=sha(output/'detector/weights/best.pt'):raise ValueError('Completed detector checksum changed')
        elif resume.is_file():
            model.train(resume=True)
        else:
            model.train(data=str(Path(data)/'detector/data.yaml'),epochs=epochs,imgsz=640,batch=4,device='cpu',workers=0,
                seed=42,deterministic=True,optimizer='AdamW',lr0=.001,cos_lr=True,patience=15,amp=False,
                project=str(output),name='detector',exist_ok=False,save=True,save_period=5,plots=True,
                single_cls=False,agnostic_nms=False,mosaic=.5,close_mosaic=10)
        write(detector_complete,dict(bestSha256=sha(output/'detector/weights/best.pt')))
        best=YOLO(str(output/'detector/weights/best.pt'))
        report=dict(scope=SCOPE,regionClasses=list(REGIONS),detectorSha256=sha(output/'detector/weights/best.pt'),classifier=classifier,results={})
        for split in ('val','test'):
            result=best.val(data=str(Path(data)/'detector/data.yaml'),split=split,imgsz=640,batch=4,device='cpu',workers=0,
                project=str(output/'evaluation'),name=split,plots=True,agnostic_nms=False)
            report['results'][split]=dict(precision=float(result.box.mp),recall=float(result.box.mr),
                map50=float(result.box.map50),map50_95=float(result.box.map),perClassMap50_95=result.box.maps.tolist())
        report.update(status='complete',limitations='No labelled material for attached labels. End-to-end object/part association requires separate review before release.')
        write(output/'evaluation.json',report)
        protocol.update(status='complete',detectorSha256=report['detectorSha256'],classifierSha256=classifier['checkpointSha256'])
        write(output/'progress.json',dict(status='complete'))
    except BaseException as error:
        protocol.update(status='interrupted',error=str(error));raise
    finally:
        write(output/'protocol.json',protocol)
        if os.name=='nt':ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


def main():
    parser=argparse.ArgumentParser(description='One YOLO11s localizer and one ResNet50 crop classifier')
    commands=parser.add_subparsers(dest='command',required=True)
    p=commands.add_parser('prepare')
    for name in ('public','taco','annotations','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--trashnet',type=Path)
    t=commands.add_parser('train')
    for name in ('data','output','pretrained'):t.add_argument('--'+name,type=Path,required=True)
    t.add_argument('--epochs',type=int,default=60);t.add_argument('--threads',type=int,default=4)
    args=vars(parser.parse_args());command=args.pop('command')
    result=prepare(**args) if command=='prepare' else train(**args)
    if result:print(json.dumps(dict(counts=result.get('counts'),scope=result.get('scope'))),flush=True)


if __name__=='__main__':main()
