"""Local coordinator for data transport only. Computation runs on wellocean."""
from pathlib import Path
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib, json, os, subprocess as sp, sys, time, fcntl, tarfile, io

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from share import Share
L=HERE.parent/"logs"
OUT=L/"roi"/"bilateral"
PIN="0105cbc30ebf5864a774ab0fe84b94c430ebe358ff7cbd4e3689eebf55dedc7f"
REMOTE="cd ~/mingqi_workspace/VDGS/Dispatch/roi_bilateral && echo '"+PIN+"  pin.sha256' | sha256sum --quiet -c - && "
TMP="/dev/shm/vdgs-bilateral-261225"
def get(p):return json.loads(p.read_bytes())
def verify(ok,msg):
    if not ok:raise ValueError(msg)
def roster():
    ns={}
    for line in (HERE/"selected.log").read_text().splitlines():
        s,gate,rc,payload=line.split(" ",3)
        c=json.loads(payload)["case"]
        verify(c["airport"]=="ZBAA" and gate==c["stand"] and c==cases[int(s)-1],"Case mismatch")
        ns[f"{int(s):04d}"]=c
    verify(len(ns)==94 and set(ns)=={f"{i:04d}" for i in get(L/"roi_ids.json")},"Roster changed")
    return ns
def fetch(n,report):
    verify((report["seq"],report["case"],report["review_adapter_sha256"])==(n,rows[n],PIN),"Adapter mismatch")
    directory=OUT/n
    directory.mkdir(exist_ok=True)
    payload=sp.check_output(["wellocean",f"cd {TMP}/{n} && test ! -e rgb.mp4 && tar -cf - *.json offset_*"],timeout=60)
    with tarfile.open(fileobj=io.BytesIO(payload),mode="r:") as tar:
        for info in tar:
            path=directory/info.name
            verify(path.resolve().is_relative_to(directory.resolve()),"Untrusted path")
            if info.isdir():path.mkdir(exist_ok=True); continue
            verify(info.isfile() and path.suffix in (".json",".png"),"Unexpected content")
            b=tar.extractfile(info).read()
            if path.exists():
                verify(path.read_bytes()==b,"Archive conflict")
            else:
                with path.open("xb") as f:f.write(b)
    verify(get(directory/"recovery.json")==report,"Report mismatch")
    if report["status"]=="recovered":
        verify(hashlib.sha256((directory/"candidate.json").read_bytes()).hexdigest()==report["calibration_sha256"],"Candidate mismatch")
    with (OUT/f"{n}.json").open("x") as f:json.dump(report,f,ensure_ascii=False,indent=2)
def relay(n):
    start=time.monotonic()
    c=rows[n]
    p=OUT/f"{n}.json"
    local=get(L/f"{n}.recheck.json")
    verify(local["case"]==c and local["status"]=="rejected" and local["exit_code"]==3,"Skip any previously recovered or pending case")
    if p.exists():
        verify(get(p)["case"]==c and get(p)["review_adapter_sha256"]==PIN,"Conflict")
        return
    if sp.check_output(["wellocean",f"test ! -e /dev/shm/vdgs-e2e/{n}/calibration.json || test -s {TMP}/{n}/recovery.json || exit 2; if test -d {TMP}/{n}; then echo archived; fi"]).strip():
        report=json.loads(sp.check_output(["wellocean",f"cat {TMP}/{n}/recovery.json"]))
    else:
        src=Path(c["airport"])/"Cal"/c["batch"]/c["id"]/"rgb.mp4"
        with closing(Share()) as conn:
            data=b"".join(conn.read(src))
        verify(hashlib.sha256(data).hexdigest()==local["rgb_sha256"],"MQ RGB digest")
        blob=json.dumps(local).encode()+b"\n"+data
        report=json.loads(sp.check_output(["wellocean",REMOTE+f"bash run.sh {n}"],input=blob,timeout=180))
    fetch(n,report)
    print(n,c["stand"],report["status"],[g.get("error","ok") for g in report["groups"]],round(time.monotonic()-start,2),flush=True)
if __name__=="__main__":
    lock=(OUT/"relay.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    cases=get(HERE.parent/"cases.json")
    rows=roster()
    if sys.argv[1]=="pilot":
        relay("0083")
    elif sys.argv[1]=="batch":
        verify(get(OUT/"0083.json")["status"]=="recovered" and (OUT/"pilot-reviewed").read_text().strip()==PIN,"Pilot not accepted")
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs={pool.submit(relay,n):n for n in rows if n!="0083"}
            errors=[]
            for j in as_completed(jobs):
                try:j.result()
                except Exception as e:
                    errors.append(jobs[j])
                    print("ERROR",jobs[j],repr(e),flush=True)
        verify(not errors,errors)
