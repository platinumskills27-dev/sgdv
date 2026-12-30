"""One off replay batch. Only outputs created by these three stages qualify."""

import fcntl
import subprocess as sp
import time
import traceback
from datetime import datetime

from inputs import Path, Share, base, binding, json, plan, put, remote
from notify import receipts, send
from publish import (
    atomic,
    closing,
    digest,
    dump,
    entries,
    manifest,
    publish,
    run,
    selected,
)

state = base / "status.json"
issues = base / "issues"
issues.mkdir(exist_ok=True)
cases = json.loads(plan.read_text())
assert len(cases) == 603 and len(
    {(r["airport"], r["batch"], r["id"]) for r in cases}
) == len(cases)
logs = base / "logs"
logs.mkdir(exist_ok=True)
cwd = 'cd "$HOME/mingqi_workspace/VDGS/Dispatch" && '


def status(stage, n=None, **kwargs):
    s = dict(
        at=datetime.now().isoformat(timespec="seconds"), stage=stage, n=n, **kwargs
    )
    print(json.dumps(s, ensure_ascii=False), flush=True)
    atomic(state, s)


def ssh(cmd, timeout=90):
    return sp.check_output(["wellocean", cmd], timeout=timeout, text=True).strip()


def clean(n):
    d = remote(n)
    ssh(f'test "$(stat -f -c %T /dev/shm)" = tmpfs && test ! -L {d} && rm -rf -- {d}')


def ready():
    return ssh(
        cwd
        + 'for s in cal infer visual render; do if test -f "$s.ready" && test -x "$s.sh"; then echo "$s"; fi; done'
    ).splitlines()


def sync(rows):
    with closing(Share()) as conn:
        manifest(conn, rows)
    if any(
        selected(r["ordinal"])
        and not (receipts / ("video-%d.json" % r["ordinal"])).exists()
        for r in rows
    ):
        sp.run(["systemctl", "--user", "start", "vdgs-upload-261225"], check=True)


def track(n, c):
    d = remote(n)
    refusal = ssh(
        f"if test -f {d}/calibration_run/match_failed.json && test ! -s {d}/calibration.json; then cat {d}/calibration_run/run.json; fi"
    )
    if refusal:
        if (
            c["airport"] == "ZBAA"
            and (logs / f"pre-{n}.log").exists()
            and not (logs / f"{n:04d}.recheck.json").exists()
        ):
            from recheck import evaluate

            evaluate(n)
        if not ssh(f"test ! -s {d}/calibration.json || echo ok"):
            raise StageError("cal", refusal, 3)
    ok = ssh(f"if test -e {d}/input.ready; then cat {d}/case.json; fi")
    if not ok:
        status("MQ", n)
        put(n, c)
        ssh(f"cd {d} && if test -s rgb.sha256; then sha256sum -c rgb.sha256; fi")
    elif json.loads(ok) != binding(c):
        raise ValueError("different case in working memory")
    for step, out in [
        ("cal", "calibration.json"),
        ("infer", "results.jsonl"),
        ("visual", "visual.jsonl"),
        ("render", "result.mp4"),
    ]:
        if ssh(f"test ! -s {d}/{out} || echo done"):
            continue
        status(step, n)
        if step in ("infer", "visual"):
            while (
                int(
                    ssh(
                        "nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | head -1"
                    )
                )
                < 2600
            ):
                status("wait-gpu", n)
                time.sleep(30)
        log = logs / f"{n:04d}.{step}.log"
        cmd = f"flock -w 1800 /dev/shm/vdgs-e2e/worker.lock nice -n 6 timeout 1800 ./{step}.sh {d}"
        with log.open("a") as f:
            result = sp.run(
                ["wellocean", cwd + cmd], stdout=f, stderr=sp.STDOUT, timeout=3660
            )
        if result.returncode == 255:
            raise ConnectionError("remote connection lost")
        if result.returncode:
            if result.returncode == 3 and step == "cal" and c["airport"] == "ZBAA":
                from recheck import evaluate

                ssh(f"cd {d} && grep '  rgb.mp4$' inputs.sha256 > rgb.sha256")
                evaluate(n)
                if ssh(f"test ! -s {d}/calibration.json || echo ok"):
                    continue
            tail = log.read_text(errors="replace")[-1200:]
            raise StageError(step, tail, result.returncode)


class StageError(Exception):
    pass


def report_case(n, c, step, detail):
    record = dict(
        n=n,
        **c,
        stage=step,
        detail=detail,
        at=datetime.now().isoformat(timespec="seconds"),
    )
    p = issues / f"{n:04d}.json"
    with closing(Share()) as conn:
        import io

        conn.put(
            Path(c["airport"]) / "Reg" / run / "issues" / p.name,
            io.BytesIO(dump(record)),
            digest(dump(record)),
            replace=True,
        )
    atomic(p, record)
    count = sum(
        json.loads(f.read_text())["stage"] == step for f in issues.glob("*.json")
    )
    if count == 1 or count % 20 == 0:
        desc = {
            "cal": "标定未通过，未进入推理",
            "infer": "识别异常",
            "visual": "视觉候选计算异常",
            "render": "合成异常",
            "qa": "验收未通过",
        }[step]
        send(
            f"{step}-issue-{count}",
            f"异常分流 · {c['airport']} {c['batch']} {c['id']} {c['stand']}\n{desc}。同类累计 {count} 组，已保留日志，单独列为待复核，继续其他组。失败样本不计入出片序号。",
        )


def replay_order():
    restricted = set(json.loads((logs / "roi_ids.json").read_text()))
    assert len(restricted) == 94 and all(1 <= n <= 401 for n in restricted)
    folder = logs / "roi"

    def completed():
        return (folder / "finished").is_file() and (folder / "summary.json").is_file()

    waiting = []
    for n in [1, 2, 402, 3, 4, 5, 603, *range(6, 402), *range(403, 603)]:
        if n in restricted and not completed():
            waiting.append(n)
        else:
            yield n
    if waiting:
        while not completed():
            status("等待原图复核", pending=len(waiting))
            time.sleep(60)
        yield from waiting


def main():
    rows = entries()
    sync(rows)
    done = {r["n"] for r in rows}
    if rows:
        clean(rows[-1]["n"])
    if not done:
        while True:
            modes = ready()
            if len(modes) == 4 and (base / "release").is_file():
                break
            status("首例联调", 1, ready=modes)
            time.sleep(20)
    failures = 0
    for n in replay_order():
        c = cases[n - 1]
        if n in done or (issues / f"{n:04d}.json").exists():
            continue
        if (base / "pause").exists():
            status("暂停", n)
            return
        try:
            if n > 1 or not ssh(f"test ! -s {remote(n)}/result.mp4 || echo ok"):
                track(n, c)
            status("验收", n)
            row = publish(n, c, len(rows) + 1)
        except (StageError, ValueError, sp.CalledProcessError) as e:
            if (
                n == 1
                or isinstance(e, sp.CalledProcessError)
                and e.cmd[0] == "wellocean"
            ):
                raise
            step = e.args[0] if isinstance(e, StageError) else "qa"
            detail = str(e)[-1400:]
            print("issue", n, step, detail, flush=True)
            report_case(n, c, step, detail)
            failures = 0 if step == "cal" and e.args[-1] == 3 else failures + 1
            if step != "cal" or n not in (602, 603):
                clean(n)
            if failures >= 3:
                send(
                    f"pause-{n}",
                    f"连续 3 组未通过，已在第 {n} 组后暂停，保留问题清单和处理日志，等待排查。",
                )
                status("连续失败暂停", n)
                return
            continue
        failures = 0
        rows.append(row)
        status("交付", n, ordinal=len(rows), plane=row["plane"], gear=row["gear"])
        sync(rows)
        clean(n)
    missing = len(cases) - len(rows)
    expected = sum(selected(i) for i in range(1, len(rows) + 1))
    sent = len(list(receipts.glob("video-*.json")))
    while sent < expected:
        status("等待飞书回执", sent=sent, expected=expected)
        sp.run(["systemctl", "--user", "start", "vdgs-upload-261225"], check=True)
        time.sleep(30)
        sent = len(list(receipts.glob("video-*.json")))
    if sent != expected:
        raise ValueError("unexpected receipt count")
    send(
        f"finish-{len(rows)}",
        f"本轮处理结束\n共 {len(cases)} 组，验收出片 {len(rows)} 组，待复核 {missing} 组。飞书已发视频 {sent} 个，发送回执核对完成。\n回放目录在 MQ/VDGS/各机场/Reg/{run}/index.html 。仅用于离线仿真。",
    )
    status(
        "有待复核" if missing else "完成",
        produced=len(rows),
        pending=missing,
        sent=sent,
    )

    (base / "finished").touch()


if __name__ == "__main__":
    lock = (base / "worker.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        main()
    except Exception as exc:
        traceback.print_exc()
        last = json.loads(state.read_text()) if state.exists() else {}
        n = last.get("n")
        status("异常重试", n, error=str(exc)[-350:])
        try:
            send(
                f"retry-{n or 0}",
                f"运行异常，已保留断点，将自动重试。当前样本 {n or '准备阶段'}，错误类型 {type(exc).__name__}。",
            )
        except Exception:
            traceback.print_exc()
        raise
