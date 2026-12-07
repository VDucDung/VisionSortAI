"""A single ResNet50 backbone, with semantic and material heads for each crop."""
from pathlib import Path
import torch
from torch import nn
from torchvision.models import resnet50, ResNet50_Weights
from . import OBJECTS, MATERIALS, SCOPE


class RegionResNet50(nn.Module):
    architecture='RegionResNet50'

    def __init__(self, pretrained=False, part_heads=None):
        super().__init__()
        net=resnet50(weights=ResNet50_Weights.IMAGENET1K_V2 if pretrained else None)
        self.backbone=nn.Sequential(*list(net.children())[:-1])
        self.object_head=nn.Linear(2048,len(OBJECTS))
        self.material_head=nn.Linear(2048,len(MATERIALS))
        self.model_version='resnet50-regions-untrained'
        self.material_supported_regions=()
        self.trained_heads=()
        self.part_material_heads=nn.ModuleDict()
        self.part_material_classes={}
        self.part_material_thresholds={}
        for region,spec in (part_heads or {}).items():
            expected={'label':['paper','plastic'],'cap':['metal','plastic']}
            if region not in expected or spec.get('classes')!=expected[region] or spec.get('validated') is not True:
                raise ValueError('Invalid or unvalidated part material head')
            if spec.get('architecture')=='linear':layer=nn.Linear(2048,2)
            elif spec.get('architecture')=='mlp128':layer=nn.Sequential(nn.Linear(2048,128),nn.ReLU(),nn.Dropout(.2),nn.Linear(128,2))
            else:raise ValueError('Unknown part head architecture')
            threshold=float(spec['threshold'])
            if not .5<=threshold<=.99:raise ValueError('Invalid part material threshold')
            self.part_material_heads[region]=layer
            self.part_material_classes[region]=tuple(spec['classes'])
            self.part_material_thresholds[region]=threshold

    def classify_features(self, features):
        result=dict(object=self.object_head(features),material=self.material_head(features))
        result.update({key+'_material':head(features) for key,head in self.part_material_heads.items()})
        return result

    def forward(self, images):
        return self.classify_features(self.backbone(images).flatten(1))


def load_model(path, device):
    payload=torch.load(Path(path),map_location='cpu',weights_only=True)
    if (payload.get('architecture')!='RegionResNet50' or payload.get('scope')!=SCOPE
        or payload.get('objectClasses')!=list(OBJECTS) or payload.get('materialClasses')!=list(MATERIALS)
        or payload.get('selectedOn')!='validation-macroF1'):
        raise ValueError('Incompatible region ResNet50 checkpoint')
    model=RegionResNet50(part_heads=payload.get('partMaterialHeads'))
    model.load_state_dict(payload['state_dict'],strict=True)
    model.model_version=payload['version']
    model.material_supported_regions=tuple(payload['materialSupportedRegions'])
    model.trained_heads=('object','material',*(k+'_material' for k in model.part_material_heads))
    return model.to(device).eval()
