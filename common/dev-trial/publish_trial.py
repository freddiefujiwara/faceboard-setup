#!/usr/bin/env python3
"""Explicit trusted-operator PR publication. Dry-run by default."""
import argparse
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"dev-github"))
from trial import approve,private_dir,git,sha,fetch_public_approved,verify_source_size,valid_text,MAX_README
from run_trial import private_read
from pr_contract import validate
from broker import GitHubTransport,publish_verified,trusted_gh,existing_gh_token

def prepare_review(state,approval,result,digest):
    a=approve(approval)
    if type(result) is not dict or set(result)!={"ok","status","proposal","bundleSha256","prUrl"} or result["ok"] is not True or result["status"]!="awaiting_operator_review" or result["prUrl"] is not None:
        raise ValueError("invalid_result")
    p=result["proposal"]
    if type(p) is not dict or p.get("jobId")!=a["jobId"] or p.get("baseSha")!=a["baseSha"] or p.get("repository")!=a["repo"]:
        raise ValueError("invalid_proposal")
    validate(p,digest,registered_repo=a["repo"],actual_base=a["baseSha"],actual_commit=p.get("commitSha"),
             actual_paths=["README.md"],actual_tests=True)
    data=private_read(private_dir(state)/(a["jobId"]+".bundle"),1024*1024)
    if hashlib.sha256(data).hexdigest()!=result["bundleSha256"]:
        raise ValueError("bundle_changed")
    return a,p,data

@contextmanager
def checked_checkout(state,approval,result,digest,*,acquire=fetch_public_approved):
    a,p,data=prepare_review(state,approval,result,digest)
    with tempfile.TemporaryDirectory(prefix="publish-readme-",dir=state) as folder:
        root=Path(folder);home=root/"home";home.mkdir(mode=0o700);repo=root/"repo";repo.mkdir(mode=0o700)
        git(repo,home,"init","--bare","--initial-branch=main","--template=")
        # Independently fetch current public main again using the exact approved
        # repository. Never trust a model-supplied source or artifact metadata.
        acquire(repo,home,a)
        verify_source_size(repo)
        base=sha(git(repo,home,"rev-parse","refs/heads/source-main"))
        if base!=a["baseSha"]:raise ValueError("stale_base")
        bundle=root/"trial.bundle";bundle.write_bytes(data);bundle.chmod(0o600)
        git(repo,home,"bundle","verify",str(bundle))
        branch=p["head"]
        git(repo,home,"fetch","--no-recurse-submodules","--no-tags","--",str(bundle),
            "refs/heads/"+branch+":refs/heads/"+branch,fixture=True)
        commit=sha(git(repo,home,"rev-parse","refs/heads/"+branch))
        def inspect(checkout):
            if checkout!=repo:raise ValueError("invalid_checkout")
            actual_base=sha(git(repo,home,"rev-parse","refs/heads/source-main"))
            actual_commit=sha(git(repo,home,"rev-parse","refs/heads/"+branch))
            paths=git(repo,home,"diff","--no-ext-diff","--no-textconv","--name-only","-z",actual_base,actual_commit).decode().split("\0")[:-1]
            original=git(repo,home,"show",actual_base+":README.md").decode("utf-8",errors="strict")
            changed=git(repo,home,"show",actual_commit+":README.md").decode("utf-8",errors="strict")
            mode=git(repo,home,"ls-tree",actual_commit,"--","README.md")
            passed=(original!=changed and valid_text(original,MAX_README) and valid_text(changed,MAX_README)
                    and mode.startswith(b"100644 blob ") and sha(git(repo,home,"rev-parse",actual_commit+"^"))==actual_base
                    and git(repo,home,"diff","--no-ext-diff","--no-textconv","--check",actual_base,actual_commit)==b"")
            return {"base":actual_base,"commit":actual_commit,"paths":paths,"tests":passed}
        if commit!=p["commitSha"]:raise ValueError("changed_commit")
        actual=inspect(repo)
        validate(p,digest,registered_repo=a["repo"],actual_base=actual["base"],actual_commit=actual["commit"],
                 actual_paths=actual["paths"],actual_tests=actual["tests"])
        yield a,p,home,repo,inspect

def review_trial(state,approval,result,*,acquire=fetch_public_approved):
    digest=result["proposal"]["digest"]
    with checked_checkout(state,approval,result,digest,acquire=acquire) as (a,p,home,repo,inspect):
        actual=inspect(repo)
        diff=git(repo,home,"diff","--no-ext-diff","--no-textconv",actual["base"],actual["commit"],"--","README.md").decode("utf-8",errors="strict")
        return {"ok":True,"status":"awaiting_operator_approval","proposal":p,"diff":diff,"prUrl":None}

def approved_publish(state,approval,result,digest,*,token=None,acquire=fetch_public_approved,transport=GitHubTransport,gh_path=None,use_existing_gh_auth=False):
    with checked_checkout(state,approval,result,digest,acquire=acquire) as (a,p,home,repo,inspect):
        # Credential lookup occurs only after independent checkout/digest verification.
        gh=trusted_gh(gh_path) if gh_path is not None or use_existing_gh_auth else None
        if use_existing_gh_auth:
            if token is not None:raise ValueError("ambiguous_credential")
            token=existing_gh_token(gh)
        selected=transport(a["repo"],token,home,gh=gh) if gh is not None else transport(a["repo"],token,home)
        return publish_verified(proposed=p,approved_digest=digest,registered_repo=a["repo"],inspect=inspect,validate=validate,
                                transport=selected,checkout=repo)

def main(argv=None,*,publish=approved_publish,review=review_trial):
    parser=argparse.ArgumentParser()
    parser.add_argument("--approval",required=True,type=Path)
    parser.add_argument("--proposal",required=True,type=Path)
    parser.add_argument("--state",required=True,type=Path)
    parser.add_argument("--approved-digest")
    credentials=parser.add_mutually_exclusive_group()
    credentials.add_argument("--credential-directory",type=Path)
    credentials.add_argument("--use-existing-gh-auth",action="store_true")
    parser.add_argument("--gh-path",type=Path)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--review",action="store_true")
    args=parser.parse_args(argv)
    try:
        if os.getuid()==0:raise ValueError("unprivileged_required")
        approval=json.loads(private_read(args.approval,8192)); result=json.loads(private_read(args.proposal,8192))
        if args.review:
            receipt=review(args.state,approval,result)
            print(json.dumps(receipt,separators=(",",":"),ensure_ascii=True))
            return 0
        prepare_review(args.state,approval,result,args.approved_digest)
        if not args.apply:
            print('{"ok":true,"status":"dry_run","prUrl":null}')
            return 0
        if args.use_existing_gh_auth:
            receipt=publish(args.state,approval,result,args.approved_digest,gh_path=args.gh_path or Path("/usr/bin/gh"),use_existing_gh_auth=True)
        else:
            if args.credential_directory is None:raise ValueError("credential_required")
            token=private_read(private_dir(args.credential_directory)/"token",512).decode("ascii").strip()
            options={"gh_path":args.gh_path} if args.gh_path is not None else {}
            receipt=publish(args.state,approval,result,args.approved_digest,token=token,**options)
        print(json.dumps(receipt,separators=(",",":"),ensure_ascii=True))
        return 0
    except Exception:
        print('{"ok":false,"code":"publication_unavailable"}')
        return 1
if __name__=="__main__":sys.exit(main())
