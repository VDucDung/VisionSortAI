"""Separate, explicitly pinned inference processes for the two user-selectable flows."""
import argparse
import os
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from trashsmart.regions.deployment import selected_classifier


def configure(profile):
    common={'OMP_NUM_THREADS':'4','MKL_NUM_THREADS':'4','MAX_CONCURRENT_PREDICTIONS':'1',
            'YOLO_TTA':'0','FIX_ESRGAN':'0','OUTPUT_DIR':str(ROOT/'outputs/dual-pipelines'/profile)}
    legacy={'PIPELINE_MODE':'material','YOLO_MODEL_SCALE':'n',
            'YOLO_WASTE_MODEL_PATH':str(ROOT/'trashsmart/models/best_new.pt'),
            'YOLO_BOTTLE_MODEL_PATH':str(ROOT/'trashsmart/models/best_new.pt'),
            'RESNET_CROP_MODEL_PATH':str(ROOT/'trashsmart/models/best_resnet50_yolo.pth'),
            'RESNET_ATTRIBUTE_MODEL_PATH':''}
    regions={'PIPELINE_MODE':'regions','YOLO_MODEL_SCALE':'s',
            'YOLO_REGION_MODEL_PATH':str(ROOT/'trashsmart/models/yolo11s-regions.pt'),
            'RESNET_REGION_MODEL_PATH':str(selected_classifier(ROOT/'trashsmart/models')) if profile=='regions' else ''}
    os.environ.update(common)
    os.environ.update(legacy if profile=='legacy' else regions)


def main():
    import sys
    parser=argparse.ArgumentParser()
    parser.add_argument('--profile',choices=('legacy','regions'),required=True)
    parser.add_argument('--port',type=int,required=True)
    args=parser.parse_args()
    configure(args.profile)
    os.chdir(ROOT);sys.path.insert(0,str(ROOT))
    import torch
    torch.set_num_threads(4)
    import uvicorn
    uvicorn.run('trashsmart.pipeline.main:app',host='127.0.0.1',port=args.port,workers=1,log_level='info')


if __name__=='__main__':main()
