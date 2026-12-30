"""Optional Playwright smoke test. Exercises both offline pages, without reading GT."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from management.manual_presets import ROOT, directory
from tests.paths import STAND_LIBRARY, VIDEO_FLEET

HOME = STAND_LIBRARY.parent.as_uri()


def download(page, selector, folder):
    with page.expect_download(timeout=20000) as task:
        page.click(selector)
    target = folder / task.value.suggested_filename
    task.value.save_as(target)
    return target


def click_pixel(page, x, y):
    coords = page.evaluate("p=>screen(p)", [x, y])
    page.locator("#canvas").click(position={"x": coords[0], "y": coords[1]})


def check_airports(browser):
    """Check the actual offline routes, including ambiguous numbers and invalid imports."""
    for airport, count, gate, other in (
        ("ZBAA", 397, "G105", "ZHEC"),
        ("ZHEC", 151, "105", "ZBAA"),
    ):
        folder = directory(airport)
        wrong = directory(other) / "stand_library.json"
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto((ROOT / "management/airports/index.html").as_uri())
        page.click(f'a[href="{airport}/Reg/StandLibrary/stand_library.html"]')
        page.fill("#query", "105")
        expect(page.locator("#photo")).to_have_attribute(
            "src", f"StandViews/{gate}.png"
        )
        if (folder / "StandViews").is_dir():
            page.wait_for_function(
                "document.querySelector('#photo')?.naturalWidth===854"
            )
        page.set_input_files("#file", wrong)
        expect(page.locator("#alert")).to_contain_text("不一致")
        page.click('a[href="editor.html"]')
        expect(page.locator("#gates option")).to_have_count(count)
        page.fill("#lookup", "105")
        page.press("#lookup", "Enter")
        expect(page.locator("#lookup")).to_have_value(gate)
        if airport == "ZHEC":
            page.fill("#lookup", "216l")
            page.press("#lookup", "Enter")
            expect(page.locator("#lookup")).to_have_value("216L")
        page.set_input_files("#input", wrong)
        expect(page.locator("#message")).to_contain_text("不一致")
        page.click('a[href="annotate.html"]')
        page.fill("#stand", "105")
        page.locator("#stand").blur()
        expect(page.locator("#stand")).to_have_value(gate)
        with page.expect_download() as saved:
            page.click("#exportDb")
        copy = json.loads(saved.value.path().read_text())
        ref = json.loads((folder / "stand_library.json").read_text())
        assert copy["manual_binding"]["airport"] == airport
        assert copy["stands"] == ref["stands"]
        page.set_input_files("#config", wrong)
        expect(page.locator("#message")).to_contain_text("不一致")
        page.close()
        print(airport, "navigation, lookup, image, binding and isolation checked")


def check(browser, folder):
    errors = []
    context = browser.new_context(viewport={"width": 1440, "height": 960})
    context.on("weberror", lambda e: errors.append(str(e.error)))
    editor = context.new_page()
    editor.goto(HOME + "/editor.html")
    editor.set_default_timeout(5000)
    expect(editor.locator("#layout option")).to_have_count(11)
    expect(editor.locator("#gates option")).to_have_count(397)
    editor.fill("#lookup", "360")
    editor.press("#lookup", "Enter")
    expect(editor.locator("#rows tbody tr")).to_have_count(2)
    editor.click("#new")
    editor.fill("#name", "测试 · 双线")
    editor.click("#planes button:text-is('A320')")
    editor.click("#add")
    editor.fill("#distance", "3.125")
    editor.click("[data-side=right]")
    editor.fill("#custom", "B737-8 C919")
    editor.click("#append")
    editor.click("#add")
    editor.fill("#distance", "3.125")
    expect(editor.locator("#save")).to_be_disabled()
    editor.fill("#distance", "1.9")
    expect(editor.locator("#index")).to_have_text("S2")
    editor.click("#remove")
    editor.click("#undo")
    expect(editor.locator("#rows tbody tr")).to_have_count(3)
    editor.click("#remove")
    template = download(editor, "#save", folder)
    lib = json.loads(template.read_text())
    (key,) = lib["layouts"]
    first, second = lib["layouts"][key]["stop_lines"]
    assert first["aircraft"] == "A320"
    assert second == {
        "id": 2,
        "aircraft": "B737-8 C919",
        "x_m": 3.125,
        "y_range_m": [-1.52, 0],
    }
    png = download(editor, "#png", folder).read_bytes()
    assert png.startswith(b"\x89PNG") and int.from_bytes(png[16:20], "big") == 1760
    with context.expect_page(timeout=5000) as opened:
        editor.click("#use")
    page = opened.value
    page.set_default_timeout(6000)
    page.on("dialog", lambda dialog: dialog.accept())
    expect(page.locator("#layout")).to_have_value(key)
    page.fill("#stand", "335")
    exported = download(page, "#exportDb", folder)
    copy = json.loads(exported.read_text())
    ref = json.loads(STAND_LIBRARY.read_text())
    assert copy["stands"]["G335"]["layout_id"] == key
    assert len(copy["stands"]) == len(ref["stands"])
    assert all(copy["stands"][k] == v for k, v in ref["stands"].items() if k != "G335")
    assert copy["layouts"][key] == lib["layouts"][key]
    print("Editor, PNG, template transfer and single-stand binding checked")
    page.set_input_files("#file", VIDEO_FLEET / "05/rgb.mp4")
    expect(page.locator("#timeline")).to_be_visible()
    page.select_option("#keyframes", "75")
    expect(page.locator("#clock")).to_contain_text("7.5 s")
    page.click("#prev")
    expect(page.locator("#clock")).to_contain_text("7.4 s")
    page.click("#next")
    expect(page.locator("#clock")).to_contain_text("7.5 s")
    failure = folder / "match_failed.json"
    failure.write_text(
        json.dumps(
            {
                "status": "match_failed",
                "stand": "G335",
                "algorithm_sha256": "0" * 64,
                "match": {"reason": "test evidence"},
            }
        )
    )
    page.set_input_files("#annotation", failure)
    expect(page.locator("#reason")).to_contain_text("test evidence")
    page.click("#useExisting")
    expect(page.locator("#rows tbody tr")).to_have_count(6)
    page.click("#focus")
    # Only interaction fixtures. These coordinates are not reference labels.
    click_pixel(page, 622.5, 443.3)
    click_pixel(page, 621.4, 385.3)
    click_pixel(page, 605.9, 442.3)
    page.click("#occlude")
    expect(page.locator("#check")).to_contain_text("B 遮挡")
    page.click("[data-point=O]")
    page.press("#canvas", "Shift+ArrowRight")
    page.click("#fit")
    page.click("#plus")
    page.click("#pan")
    page.locator("#canvas").hover()
    page.mouse.down()
    page.mouse.move(410, 385, steps=3)
    page.mouse.up()
    page.click("#pan")
    saved = download(page, "#save", folder)
    doc = json.loads(saved.read_text())
    assert doc["source"]["frame_index"] == 75 and doc["stand"] == "G335"
    assert doc["status"] == "manual_review" and "T_stand_from_lidar" not in doc
    assert doc["auto_rejection"] == json.loads(failure.read_text())
    assert doc["points_px"]["B"] is None and doc["occluded"] == ["B"]
    assert abs(doc["points_px"]["O"][0] - 622.6) < 0.02
    assert len(doc["preview"]["stops"]) == 6
    page.click("#next")
    expect(page.locator("#clock")).to_contain_text("7.6 s")
    expect(page.locator("#save")).to_be_disabled()
    page.set_input_files("#annotation", saved)
    expect(page.locator("#message")).to_contain_text("还原")
    assert page.evaluate("points") == doc["points_px"]
    expect(page.locator("#frame")).to_have_value("75")
    page.set_input_files("#file", VIDEO_FLEET / "01/rgb.mp4")
    expect(page.locator("#clock")).to_contain_text("0.0 s")
    expect(page.locator("#failure")).to_be_hidden()
    page.set_input_files("#annotation", saved)
    expect(page.locator("#message")).to_contain_text("不符")
    expect(page.locator("#save")).to_be_disabled()
    print("Video seek, original pixels, occlusion, restore and file mismatch checked")
    standalone = browser.new_page(viewport={"width": 390, "height": 844})
    standalone.on("pageerror", lambda e: errors.append(str(e)))
    standalone.goto(HOME + "/annotate.html")
    standalone.set_input_files("#config", template)
    expect(standalone.locator("#layout")).to_have_value(key)
    standalone.set_input_files("#file", folder / (key + ".png"))
    expect(standalone.locator("#source")).to_contain_text("1760")
    click_pixel(standalone, 800, 445)
    click_pixel(standalone, 800, 222)
    expect(standalone.locator("#check")).to_contain_text("尺寸")
    assert standalone.evaluate("document.documentElement.scrollWidth<=innerWidth")
    standalone.goto(HOME + "/editor.html")
    assert standalone.evaluate("document.documentElement.scrollWidth<=innerWidth")
    standalone.set_input_files("#input", template)
    expect(standalone.locator("#name")).to_have_value("测试 · 双线")
    assert not errors, errors
    print("Fresh browser import, image size mismatch and mobile widths checked")
    standalone.close()
    context.close()


if __name__ == "__main__":
    with sync_playwright() as p, TemporaryDirectory() as tmp:
        chromium = p.chromium.launch()
        check_airports(chromium)
        check(chromium, Path(tmp))
        chromium.close()
