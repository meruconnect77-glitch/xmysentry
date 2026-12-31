"""Refresh always; publish static fallbacks only for meaningful changes or heartbeat."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import subprocess

HEARTBEAT = timedelta(hours=2)
# Ignore only known retrieval/check timestamps and per-run counters.
VOLATILE = {'updated_at','updated_at_ts','collected_at','checked_at','last_attempted',
            'last_success','latest_success','next_refresh','bills_checked_at',
            'new_records','duplicates_excluded'}
STATIC = {'data/snapshot.json','data/war-snapshot.json','data/politics-snapshot.json','data/ai-snapshot.json'}

def normalise(value):
    if isinstance(value,dict):return {k:normalise(v) for k,v in value.items() if k not in VOLATILE}
    if isinstance(value,list):
        rows=[normalise(v) for v in value]
        # The order of records can change just because of retrieval time.
        # Preserve array ordering for non-record values, e.g. category labels.
        if rows and all(isinstance(v,dict) for v in rows):
            return sorted(rows,key=lambda v:json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')))
        return rows
    return value

def decision(old,new,now,manual=False):
    if manual:return True,'manual refresh'
    if set(old)!=set(new):return True,'dataset files changed'
    for key in sorted(new):
        if normalise(old[key])!=normalise(new[key]):return True,f'content or source health changed: {key}'
    # Heartbeat prevents a quiet news period from leaving the static timestamp indefinitely stale.
    try:
        raw=old['data/snapshot.json']['updated_at']
        stamp=datetime.fromisoformat(raw.replace('Z','+00:00'))
        if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
        if now-stamp>=HEARTBEAT:return True,'two-hour static heartbeat'
        if stamp>now:return True,'clock/version changed'
    except (KeyError,ValueError,TypeError,AttributeError):
        return True,'missing publication timestamp'
    return False,'no material changes; live collector/database already refreshed'

def main():
    p=argparse.ArgumentParser();p.add_argument('--github-output',required=True);p.add_argument('--manual',action='store_true');args=p.parse_args()
    paths=STATIC|{str(p) for p in Path('data/global').glob('*.json')}
    tracked=subprocess.check_output(['git','ls-tree','-r','--name-only','HEAD','data/global'],text=True).splitlines()
    paths|={p for p in tracked if p.endswith('.json')}
    old={};new={}
    try:
        for path in paths:
            result=subprocess.run(['git','show','HEAD:'+path],capture_output=True,text=True)
            if result.returncode==0:old[path]=json.loads(result.stdout)
            if Path(path).exists():new[path]=json.loads(Path(path).read_text())
        publish,reason=decision(old,new,datetime.now(timezone.utc),args.manual)
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        # Never suppress a build on uncertain comparison.
        publish,reason=True,'comparison unavailable; publishing conservatively'
    with open(args.github_output,'a') as f:f.write(f'publish={str(publish).lower()}\n')
    print(f'Publish static snapshot: {publish}; {reason}')

if __name__=='__main__':main()
