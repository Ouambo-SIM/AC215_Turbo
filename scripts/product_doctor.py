"""Read-only checks before starting the local MS4 Turbo product."""
from pathlib import Path
import os
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
env=ROOT/'secrets/turbo.env'
required=['SUPABASE_URL','SUPABASE_KEY','OPENAI_API_KEY','WANDB_API_KEY','REFERENCE_MODEL_URI']


def main():
    problems=[]
    print('Project:',ROOT)
    p=subprocess.run(['git','branch','--show-current'],cwd=ROOT,capture_output=True,text=True)
    print('Git branch:',p.stdout.strip() or 'unknown')
    if not shutil.which('docker'): problems.append('Docker Desktop/CLI not found')
    adc=Path.home()/'.config/gcloud/application_default_credentials.json'
    print('Google ADC file:', 'present' if adc.is_file() else 'missing')
    if not adc.is_file(): problems.append('Run gcloud auth application-default login on your Mac')
    if not env.is_file():
        problems.append('Create secrets/turbo.env using secrets/turbo.env.example')
        print('Secrets file: MISSING')
    else:
        settings={}
        for line in env.read_text().splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                key,value=line.split('=',1);settings[key.strip()]=value.strip()
        print('Secrets file: present')
        for k in required:
            v=settings.get(k,'')
            configured=bool(v) and 'REPLACE_' not in v and 'YOUR-' not in v
            print(f'  {k}:', 'configured' if configured else 'missing / placeholder')
            if not configured:problems.append(f'Set {k} in secrets/turbo.env')
    compose=ROOT/'src/app/docker-compose.integration.yml'
    print('Compose integration file:', 'present' if compose.is_file() else 'missing')
    if not compose.is_file():problems.append('Install the integration patch first')
    if problems:
        print('\nNEEDS ATTENTION:')
        for p in problems:print(' -',p)
        sys.exit(2)
    print('\nLocal prerequisites are present. Real IAM permissions and remote services still need verification.')


if __name__ == '__main__':main()
