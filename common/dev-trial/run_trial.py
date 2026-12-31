#!/usr/bin/env python3
"""Explicit trusted-operator preparation. Default dry-run. Never publishes."""
import argparse
import json
import os
import stat
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from trial import approve, prepare_trial, private_dir
from model_loop import GeminiTrialTransport

def private_read(path, limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("unsafe_file")
        data=f.read(limit+1)
    if len(data)>limit:raise ValueError("file_limit")
    return data

def main(argv=None, *, prepare=prepare_trial, transport=GeminiTrialTransport):
    parser=argparse.ArgumentParser()
    parser.add_argument("--approval",type=Path,required=True)
    parser.add_argument("--state",type=Path,required=True)
    parser.add_argument("--model-directory",type=Path)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args(argv)
    try:
        if os.getuid()==0:raise ValueError("unprivileged_required")
        approved=approve(json.loads(private_read(args.approval,8192)))
        private_dir(args.state)
        if not args.apply:
            print('{"ok":true,"status":"dry_run","prUrl":null}')
            return 0
        if args.model_directory is None:raise ValueError("operator_model_required")
        folder=private_dir(args.model_directory)
        config=json.loads(private_read(folder/"model.json",1024))
        if type(config) is not dict or set(config)!={"version","model"} or type(config["version"]) is not int or config["version"]!=1:
            raise ValueError("invalid_config")
        key=private_read(folder/"api-key",512).decode("ascii").strip()
        generate=transport(config["model"],key)
        result=prepare(args.state,approved,generate=generate)
        # Only the exact bounded proposal metadata, no API key, code or task.
        print(json.dumps(result,separators=(",",":"),ensure_ascii=True))
        return 0
    except Exception:
        print('{"ok":false,"code":"trial_unavailable"}')
        return 1
if __name__=="__main__":sys.exit(main())
