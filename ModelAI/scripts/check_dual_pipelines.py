"""Readiness checks, optionally run the same image through both live AI services."""
import argparse
import json
from pathlib import Path
import time
import requests

ROOT = Path(__file__).resolve().parents[1]


def wait_ready(url):
    deadline = time.monotonic() + 45
    last_error = None
    while time.monotonic() < deadline:
        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            return response
        except requests.RequestException as error:
            last_error = error
            time.sleep(1)
    raise RuntimeError(f'Service not ready: {url}') from last_error


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', type=Path, help='Optional image to send to each prediction endpoint')
    args = parser.parse_args()
    report = {'checkedUtc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'services': {}}
    for name, port, architecture in [('legacy', 8000, 'YOLO11n'), ('regions', 8001, 'YOLO11s')]:
        base = f'http://127.0.0.1:{port}'
        response = wait_ready(f'{base}/health')
        health = response.json()
        assert health.get('modelsReady') is True, health
        assert health['modelVersions'] == {'detector': architecture, 'classifier': 'ResNet50'}, health
        entry = {'health': health}
        if args.image:
            started = time.monotonic()
            with args.image.open('rb') as image:
                response = requests.post(f'{base}/predict-image', files={'file': (args.image.name, image, 'image/jpeg')}, timeout=180)
            response.raise_for_status()
            result = response.json()
            assert result['modelVersions']['detector'] == architecture, result.get('modelVersions')
            assert result['analysisMode'] == ('object_part_cascade' if name == 'regions' else 'bottle_attributes')
            entry.update(image=args.image.name, elapsedSeconds=round(time.monotonic()-started, 2),
                         prediction=result)
        report['services'][name] = entry
    response = wait_ready('http://127.0.0.1:8080/api/v1/system/info')
    info = response.json()
    assert info.get('pipelineApiVersion') == 1, info
    assert {p['key'] for p in info['pipelines']} == {'legacy', 'regions'}, info
    report['backend'] = info
    response = wait_ready('http://127.0.0.1:5173/User/index.html')
    report['frontendStatus'] = response.status_code
    output = ROOT/'outputs/dual-pipelines'/('live-verification.json' if args.image else 'readiness-verification.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    for name, entry in report['services'].items():
        result = entry.get('prediction', {})
        print(json.dumps(dict(profile=name, ready=True, versions=entry['health']['modelVersions'],
            image=entry.get('image'), elapsedSeconds=entry.get('elapsedSeconds'),
            count=result.get('count'), componentCount=result.get('componentCount')), ensure_ascii=True), flush=True)
    print(f'Backend and frontend ready. Evidence: {output}', flush=True)


if __name__ == '__main__':
    main()
