"""Small read-only probe of declared public packaging-component metadata.

Metadata is evidence to review, not automatically accepted crop training labels.
No user photos or account information are sent to the public service.
"""
import json
from pathlib import Path
import time
import requests

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'outputs/classifier-recovery-20261205/public-source-probe'


def taxonomy_id(value):
    return value.get('id','') if isinstance(value,dict) else value if isinstance(value,str) else ''


def main():
    OUTPUT.mkdir(parents=True,exist_ok=True)
    session=requests.Session()
    session.headers['User-Agent']='VisionSortAI-Research/1.0 (read-only academic packaging metadata inspection)'
    candidates=[];failures=[]
    for category in ('en:waters','en:beers','en:fruit-juices'):
        params=dict(categories_tags=category,page_size=100,page=1,
            fields='code,product_name,brands,packagings,packaging,packaging_text_en,packaging_text_fr,image_front_url')
        try:
            cache=OUTPUT/(category.split(':')[1]+'.json')
            if cache.exists():payload=json.loads(cache.read_text(encoding='utf-8'))
            else:
                response=session.get('https://world.openfoodfacts.org/api/v2/search',params=params,timeout=25)
                response.raise_for_status();payload=response.json()
                cache.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            for product in payload.get('products',[]):
                for part in product.get('packagings',[]):
                    shape=taxonomy_id(part.get('shape'))
                    material=taxonomy_id(part.get('material'))
                    if ('label' in shape or 'sleeve' in shape) and material:
                        candidates.append(dict(code=product.get('code'),shape=shape,material=material,
                            originalText={k:v for k,v in product.items() if k.startswith('packaging_text_') and v},
                            imageUrl=product.get('image_front_url'),reviewRequired=True))
            print(json.dumps(dict(category=category,products=len(payload.get('products',[])),labelCandidates=len(candidates))),flush=True)
        except (requests.RequestException,ValueError) as error:
            failures.append(dict(category=category,error=type(error).__name__))
            print(json.dumps(dict(category=category,error=type(error).__name__)),flush=True)
        time.sleep(7)
    report=dict(source='https://openfoodfacts.github.io/documentation/docs/Product-Opener/dev/explain-packaging-data/',
        candidates=candidates,failures=failures,automaticallyUsedForTraining=False)
    (OUTPUT/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(totalCandidates=len(candidates),failures=failures)),flush=True)


if __name__=='__main__':main()
