"""Safely check Turbo integration without modifying production unless explicitly opted in."""
import argparse
import json
import mimetypes
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


def request(url, method="GET", data=None, headers=None, timeout=30):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf8', 'replace')
        raise RuntimeError(f"{method} {url} -> HTTP {e.code}: {body[:500]}") from e


def job(base, path, body, deadline):
    accepted = request(base + path, 'POST', json.dumps(body).encode(), {'Content-Type':'application/json'})
    job_id = accepted.get('job_id')
    if not job_id: raise RuntimeError(f"Missing job_id from {path}: {accepted}")
    print(f"Started {path} job {job_id}")
    while time.monotonic() < deadline:
        response = request(f"{base}/jobs/{job_id}")
        if response['status'] == 'done':
            result = response.get('result') or {}
            print('Finished:', json.dumps({'incident_id':result.get('incident_id'), 'findings':len(result.get('findings',[])), 'experiments':len(result.get('experiments',[])), 'recommendation': (result.get('recommendation') or {}).get('action')}, indent=2))
            return result
        if response['status'] == 'error': raise RuntimeError(f"Agent job error: {response.get('error')}")
        time.sleep(3)
    raise TimeoutError(f"Agent job {job_id} exceeded the allowed smoke-test duration")


def multipart_model(p):
    boundary = '----Turbo' + uuid.uuid4().hex
    raw = p.read_bytes()
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{p.name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode() + raw + f'\r\n--{boundary}--\r\n'.encode()
    return body, {'Content-Type':f'multipart/form-data; boundary={boundary}'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base',default='http://127.0.0.1:8080/api')
    parser.add_argument('--model',type=Path,help='ONLY a model you created and trust; will overwrite the reference baseline')
    parser.add_argument('--ack-replace-reference',action='store_true')
    parser.add_argument('--experiment',action='store_true',help='Triggers paid remote training if available')
    parser.add_argument('--timeout',type=int,default=2400)
    args=parser.parse_args()
    base=args.base.rstrip('/')
    health=request(base+'/health');ready=request(base+'/ready')
    print('API health:',json.dumps(health))
    print('Setup checks:',json.dumps(ready,indent=2))
    if not args.model:
        print('Connectivity check passed. No model uploaded; no paid cloud/LLM operations performed.')
        return
    if not args.ack_replace_reference:
        parser.error('--model requires --ack-replace-reference (upload replaces reference model in GCS)')
    if args.model.suffix.lower() not in ('.joblib','.pkl') or not args.model.is_file():
        parser.error('Model must be an existing trusted .joblib/.pkl file')
    if not ready['configured']:
        raise RuntimeError('Fix /api/ready configuration checks before live operations')
    data, headers=multipart_model(args.model)
    model=request(base+'/models/upload','POST',data,headers,timeout=180)
    print('Reference model uploaded to:',model['model_uri'])
    deadline=time.monotonic()+args.timeout
    evaluation=job(base,'/evaluations',{'model_version':model['model_version']},deadline)
    if args.experiment:
        exp=job(base,'/experiments',{'incident_id':evaluation.get('incident_id')},deadline)
        for e in exp.get('experiments',[]):
            print('Experiment candidate:',e.get('experiment_id'),'artifact:',e.get('artifact_ref'))
        print('No automatic approval occurs. Review the candidate in the browser before approving.')
    else:
        print('Evaluation succeeded. Review results in the dashboard before starting a training experiment.')


if __name__=='__main__':
    try: main()
    except Exception as e:
        print('SMOKE TEST FAILED:', e, file=sys.stderr)
        sys.exit(1)
