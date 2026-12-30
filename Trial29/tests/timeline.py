from playwright.sync_api import sync_playwright
from pathlib import Path
import sys, json

url = Path(sys.argv[1]).resolve().as_uri()
with sync_playwright() as pw:
    b = pw.chromium.launch(
        executable_path=str(
            next(
                Path.home().glob(
                    ".cache/ms-playwright/chromium_headless_shell-1259/*/chrome-headless-shell"
                )
            )
        ),
        args=["--no-sandbox"],
    )
    p = b.new_page(viewport={"width": 1366, "height": 768}, device_scale_factor=0.8)
    errors = []
    p.on("pageerror", lambda err: errors.append(str(err)))
    p.goto(url + "/index.html")

    def wait():
        p.wait_for_function("getViewerState().scan && !getViewerState().busy")
        assert not errors, errors
        return p.evaluate("getViewerState()")

    wait()
    count = p.evaluate("catalog.length")
    p.click("#summary")
    assert p.locator("tbody tr").count() == count
    assert p.locator("tr.assisted button").all_text_contents() == ["0007", "0009"]
    assert "自动标定 8 组" in p.locator("#breakdown").inner_text()
    assert "辅助标定 2 组" in p.locator("#breakdown").inner_text()
    p.screenshot(path="logs/overview.png")
    p.click("#return")
    for i in range(count):
        p.click("#summary")
        p.locator("tbody button").nth(i).click()
        s = wait()
        assert s["mode"] in ["AIRCRAFT", "STOP", "NONE"]
        if i == 1:
            p.screenshot(path="logs/detail.png")
        for mode, button in [("GUIDE", "#guideto"), ("STOP", "#stopto")]:
            if p.is_disabled(button):
                continue
            p.click(button)
            s = wait()
            assert s["screen"] == mode, s
            if mode == "STOP":
                assert p.evaluate("f.guide.screen.symbol") == "STOP"
                if i == 1:
                    p.screenshot(path="logs/stop.png")
            if mode == "GUIDE":
                assert p.evaluate(
                    "f.guide.screen.distance_text && f.guide.distance_raw_m>=0"
                )
        assert p.evaluate(
            "document.documentElement.scrollWidth<=innerWidth && document.documentElement.scrollHeight<=innerHeight"
        )
        assert p.evaluate(
            'Array.from(document.querySelectorAll("nav,article,header,footer")).every(x=>x.scrollWidth<=x.clientWidth+2)'
        )
        print("passed", s["id"], flush=True)
    b.close()
