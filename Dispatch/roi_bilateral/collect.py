"""Transfer sealed local reports and file checksums to the wellocean auditor."""
import hashlib,sys,json,subprocess as sp,os
from pathlib import Path
from relay import OUT, L, REMOTE, PIN, get, verify
def archive(directory,n):
    files={str(p.relative_to(directory/n)):hashlib.file_digest(p.open("rb"),"sha256").hexdigest()
           for p in (directory/n).rglob("*") if p.is_file()}
    return dict(report=get(directory/(n+".json")),files=files)
def main():
    ns=[f"{i:04d}" for i in get(L/"roi_ids.json")]
    mode=sys.argv[1]
    if mode=="subset":
        ns=sys.argv[2:]
    else:
        verify(mode=="all" and len(ns)==94 and (OUT/"pilot-reviewed").read_text().strip()==PIN,"Scope")
    payload=dict(full=archive(OUT.parent,"0083"),cases={})
    for n in ns:
        prev=get(L/(n+".recheck.json"))
        payload["cases"][n]=dict(prior=prev,case=prev["case"],**archive(OUT,n))
    cmd=REMOTE+"""sha256sum --quiet -c pin.sha256 && ROOT=$HOME/mingqi_workspace/VDGS && unset PYTHONHOME VDGS_REDIS_URL && export PYTHONPATH="$ROOT/Calibration/src:$ROOT/Dispatch:$PWD" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 PYTHONNOUSERSITE=1 && nice -n 19 "$ROOT/Calibration/src/.venv/bin/python" -P -B audit_batch.py """+mode
    result=sp.check_output(["wellocean",cmd],input=json.dumps(payload).encode(),timeout=120)
    if mode=="subset":
        print(result.decode());return
    r=json.loads(result)
    verify(r["total"]==r["verified_calibration_files"]+r["verified_no_output_for_rejected"]==94 and
           r["all_archives_verified"] and r["all_prior_rejections_unchanged"] and r["pending"]==0 and
           r["adapter_sha256"]==PIN and r["audit_sha256"]==hashlib.sha256(Path("audit_batch.py").read_bytes()).hexdigest(),"Audit incomplete")
    path=OUT.parent/"summary.json"
    with path.open("xb") as f:
        f.write(result);f.flush();os.fsync(f.fileno())
    verify(get(path)==r,"Summary changed")
    print({k:r[k] for k in ["total","recovered","rejected","by_stand","failure_classes","max_pairwise_among_recovered","rejected_ids"]})
if __name__=="__main__":main()
