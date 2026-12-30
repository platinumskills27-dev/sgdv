import sys, shutil, json, os, time, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

base = Path(__file__).resolve().parents[1]
tmp = tempfile.TemporaryDirectory(dir="/dev/shm")
mock = len(sys.argv) == 1
if mock:
    root = Path(tmp.name) / "web"
    shutil.copytree(base / "viewer", root)
    (root / "data/demo").mkdir(parents=True)
    (root / "catalog.js").write_text(
        'window.catalog=[{id:"demo",count:3,start:0,step:3,stand:"TEST",goal:"S2",lines:[["S1",0],["S2",3]],plan:"TEST"}]'
    )
    (root / "data/demo/0.js").write_text(
        'ipsPut("demo/0",[1,2,3].map(k=>({scan:k,ms:k*100,q:"",guide:{lidar_scan_id:k,screen:{template:"WAIT",symbol:"NONE"}}})))'
    )
else:
    root = Path(sys.argv[1]).resolve()
with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path=str(
            next(
                Path.home().glob(
                    ".cache/ms-playwright/chromium_headless_shell-1259/*/chrome-headless-shell"
                )
            )
        ),
        args=["--no-sandbox", "--allow-file-access-from-files"],
    )
    page = b.new_page(viewport=dict(width=1680, height=865), device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "console", lambda m: errors.append(m.text[:250]) if m.type == "error" else None
    )
    page.goto((root / "index.html").as_uri(), wait_until="domcontentloaded")

    def wait(n=None):
        page.wait_for_function(
            "i=>window.getViewerState && !getViewerState().busy && (i===null||i===getViewerState().index)",
            arg=n,
            timeout=60000,
        )
        state = page.evaluate("getViewerState()")
        assert not errors, errors
        assert state["scan"] == state["index"] + 1 and (mock or state["points"] > 0), (
            state
        )
        return state

    def seek(n):
        page.evaluate("i=>{stop();seek(i)}", n)
        return wait(n)

    wait()
    gs = page.evaluate("catalog")
    for g in gs:
        page.select_option("#cases", g["id"])
        state = wait(g["start"])
        print(state, flush=True)
        assert state["id"] == g["id"]
        if not mock:
            assert state["video"] == state["scan"] + 1
            path = base / "logs" / ("case-" + g["id"] + ".png")
            page.screenshot(path=str(path))
        page.click("#details")
        page.click("#close")
        page.click("#project")
        page.click("#boxes")
        for btn in ["俯视", "正视", "三维"]:
            page.get_by_role("button", name=btn, exact=True).click()
        page.click("#project")
        page.click("#boxes")
        page.click("#plus")
        page.click("#reset")
        seek(0)
        page.click("#play")
        page.wait_for_function("getViewerState().index>0")
        page.evaluate("stop()")
        seek(g["count"] // 2)
        last = seek(g["count"] - 1)
        if not mock:
            assert not last["video"]
        assert not errors, errors
    b.close()
    print("OK", len(gs), flush=True)
