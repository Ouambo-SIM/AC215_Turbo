"""DVC stage CLI. Snapshot is separated from deterministic processing."""
import argparse
import hashlib
import json
from pathlib import Path
import pandas as pd
from .config import load_customer_config
from .config_builder import generate_trainer_config,save_config
from .preprocessing import prepare_records
from .supabase_source import fetch_records
from .tracking import track_preprocessing

def sha256(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()

def snapshot(config_path, dest):
    cfg=load_customer_config(config_path)
    records=fetch_records(cfg)
    if not records:
        raise ValueError("Supabase returned no records; check table, RLS and filter")
    dest=Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w",encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record,sort_keys=True,default=str)+"\n")
    print(f"Saved {len(records)} records to {dest}; SHA256={sha256(dest)}")

def preprocess(config_path, snapshot_path, dest, report_path, trainer_config_path, wandb=False):
    cfg=load_customer_config(config_path)
    snapshot_path=Path(snapshot_path)
    records=[json.loads(l) for l in snapshot_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    processed,report=prepare_records(records,cfg)
    digest=sha256(snapshot_path)
    report["snapshot_sha256"]=digest
    dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True)
    processed.to_parquet(dest,index=False)
    config=generate_trainer_config(cfg, [c for c in processed.columns if c!=cfg.features.target], digest)
    trainer_sha=save_config(config, trainer_config_path)
    report["trainer_config_sha256"]=trainer_sha
    report_path=Path(report_path);report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,indent=2,default=str)+"\n",encoding="utf-8")
    runid=track_preprocessing(report,cfg,digest,wandb)
    print(f"Processed {len(processed)} rows x {len(processed.columns)} cols. W&B run: {runid or 'disabled'}")

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="command",required=True)
    s=sub.add_parser("snapshot")
    s.add_argument("--config",required=True);s.add_argument("--output",required=True)
    p=sub.add_parser("preprocess")
    p.add_argument("--config",required=True);p.add_argument("--snapshot",required=True)
    p.add_argument("--output",required=True);p.add_argument("--report",required=True)
    p.add_argument("--trainer-config",required=True);p.add_argument("--wandb",action="store_true")
    args=parser.parse_args()
    if args.command=="snapshot":snapshot(args.config,args.output)
    else:preprocess(args.config,args.snapshot,args.output,args.report,args.trainer_config,args.wandb)
if __name__=="__main__":main()
