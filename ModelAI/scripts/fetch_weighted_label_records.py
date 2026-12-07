"""Fetch the official component-weight export and isolate declared label materials."""
import csv
import io
import json
from pathlib import Path
import requests

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/classifier-recovery-20261205/weighted-source'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    url='https://static.openfoodfacts.org/data/packagings.packagings-with-weights.csv'
    target=OUT/'components.tsv'
    if not target.exists():
        response=requests.get(url,headers={'User-Agent':'VisionSortAI-Research/1.0 (public packaging dataset research)'},stream=True,timeout=30)
        response.raise_for_status();buffer=bytearray()
        for chunk in response.iter_content(65536):
            buffer.extend(chunk)
            if len(buffer)>50_000_000:raise ValueError('Export exceeds bounded research download')
        target.write_bytes(buffer)
    all_rows=list(csv.DictReader(io.StringIO(target.read_text(encoding='utf-8-sig')),delimiter='\t'))
    bottle_codes={r['code'] for r in all_rows if r.get('shape')=='en:bottle'}
    rows=[]
    for row in all_rows:
        if row.get('shape')!='en:label':continue
        if row.get('material') in {'en:paper','en:other-paper','en:uncoated-paper','en:coated-paper'}:material='paper'
        elif row.get('parent_material')=='en:plastic':material='plastic'
        else:continue
        if not (row.get('weight_measured') or row.get('weight_specified')):continue
        row={**row,'materialClass':material,'productHasBottle':row['code'] in bottle_codes}
        rows.append(row)
    (OUT/'labels.json').write_text(json.dumps(dict(source=url,records=rows),ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(rows=len(rows),products=len({r['code'] for r in rows}),materials={m:sum(r['materialClass']==m for r in rows) for m in ('paper','plastic')},
        bottleLabels={m:sum(r['materialClass']==m and r['productHasBottle'] for r in rows) for m in ('paper','plastic')})),flush=True)


if __name__=='__main__':main()
