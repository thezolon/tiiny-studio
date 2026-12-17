"""The Video tab in the web UI, clicked through against the fake Tiiny: the shapes, resolutions and lengths on offer are the
loaded model's own (the 2026-12 package: up to 15 s at 768p and 8 s at 480p; the older one: whole seconds up to 7), what was
picked is what the Tiiny is asked for, and the panel fits every window size.
Needs: pip install playwright==1.64.1 && python -m playwright install chromium. Never contacts a real device.
Usage: python testdata/video_ui_check.py [--server rust]   (see ui_server.py). Also fails on JavaScript errors.
VIDEO_SHOTS=<folder> keeps a screenshot of the panel at every window size."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "testdata"))
import fake_tiiny  # noqa: E402
import ui_server  # noqa: E402

SIZES = [(1280, 860), (960, 540), (800, 600), (375, 812)]
fake, device = fake_tiiny.start()
fake.state.flags["video_grid"] = True
data = tempfile.mkdtemp(prefix="uivideo-")
kind = ui_server.server_kind()
srv = ui_server.Server(kind, data, device)
js_errors = []
ok = []


def check(what, got, want=True):
    ok.append(got == want)
    print(("PASS " if got == want else "FAIL ") + what + ("" if got == want else f": {got!r}, not {want!r}"), flush=True)


def clips():
    """What the studio has asked the fake to render so far."""
    posts = [r["body"] for r in fake.state.requests if (r["method"], r["path"]) == ("POST", "/v1/videos")]
    return [{k: b.get(k) for k in ("size", "frames", "seconds", "steps")} for b in posts]


try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        page = p.chromium.launch().new_page(viewport={"width": 1280, "height": 860})
        ui_server.watch(page, js_errors)

        def field(label):
            return page.locator("#vPanel .field").filter(has=page.locator(".label", has_text=label))

        def options(label):
            return [t.strip() for t in field(label).locator("button").all_inner_texts()]

        def picked(label):
            return [t.strip() for t in field(label).locator("button[aria-pressed=true]").all_inner_texts()]

        def pick(label, option):
            field(label).get_by_role("button", name=option, exact=True).click(timeout=3000)

        def open_video():
            page.goto(srv.base + "/")
            page.wait_for_load_state("networkidle")
            page.get_by_role("tab", name="Video").click()

        def load(on):
            """Load or unload the video model and have the page look at the models again (it does so by itself only now and then)."""
            srv.post("/api/model/launch" if on else "/api/model/stop", {"id": fake_tiiny.VIDEO})
            for _ in range(100):  # not wait_for_function: it takes an async function's promise for a yes
                if page.evaluate("""async (id) => { await loadModels(true);
                  return S.allModels.find((m) => m.id === id)?.status === 'running'; }""", fake_tiiny.VIDEO) == on:
                    return
                page.wait_for_timeout(200)
            raise SystemExit(f"the video model didn't {'load' if on else 'unload'} within 20 s")

        def make(prompt):
            page.locator("#vPanel textarea").fill(prompt)
            page.locator("#vGo").click()
            page.wait_for_function("(text) => S.history.some((e) => e.kind === 'video' && e.params.prompt === text)", arg=prompt, timeout=30000)

        def estimates(*measured):
            """The estimate at 4 steps stays within a tenth of what the real device took."""
            for size, secs, took in measured:
                guess = page.evaluate("([size, secs]) => VideoWS.estimate(size, secs, 4)", [size, secs])
                check(f"{secs} s at {size} took {took} s, estimated {guess:.0f}", abs(guess / took - 1) < 0.1)

        # --- a choice left over from another package (its size isn't on offer, and it's past the hour) ---
        open_video()
        page.evaluate("""() => { store.set("video.size", "768x1024"); store.set("video.seconds", 7); store.set("video.steps", 7); }""")
        open_video()
        check("a saved size that isn't on offer gives way to 16:9 at 480p", (picked("Shape"), picked("Resolution")), (["16:9"], ["480p"]))
        page.evaluate("() => localStorage.clear()")

        # --- a model that hasn't been loaded in this browser: the older package's options ---
        open_video()
        check("shapes before the model is loaded", options("Shape"), ["16:9", "9:16"])
        check("lengths before the model is loaded", options("Length"), ["2 s", "3 s", "5 s", "7 s"])

        # --- the 2026-12 package ---
        load(True)
        page.wait_for_function(f"() => typeof S.modelInfo[{fake_tiiny.VIDEO!r}] === 'object'", timeout=10000)
        pick("Shape", "3:4")
        pick("Resolution", "768p")
        check("lengths at 768p", options("Length"), ["5 s", "7 s", "8 s", "10 s", "12 s", "15 s"])
        pick("Length", "15 s")
        pick("Resolution", "480p")
        check("lengths at 480p", options("Length"), ["5 s", "7 s", "8 s"])
        check("480p takes its longest instead of 15 s", picked("Length"), ["8 s"])
        pick("Resolution", "768p")
        check("back at 768p it is 15 s again", picked("Length"), ["15 s"])
        pick("Shape", "1:1")
        check("another shape keeps the resolution", picked("Resolution"), ["768p"])
        pick("Shape", "3:4")
        pick("Length", "7 s")
        make("UI TEST a red apple rolls")
        check("3:4, 768p, 7 s is what the Tiiny is asked for", clips()[-1], {"size": "768x1024", "frames": 175, "seconds": None, "steps": 4})
        estimates(("480x480", 5, 170), ("480x480", 8, 278), ("768x768", 5, 643), ("768x1344", 5, 1631))

        # --- every window size: nothing in the panel needs sideways scrolling ---
        for w, h in SIZES:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(200)
            if os.environ.get("VIDEO_SHOTS"):
                page.screenshot(path=str(Path(os.environ["VIDEO_SHOTS"]) / f"video-{w}x{h}.png"))
            check(f"the panel fits at {w}x{h}", page.evaluate("""() => { let e = document.querySelector('#vPanel'); let over = 0;
              for (; e && e !== document.body; e = e.parentElement) over = Math.max(over, e.scrollWidth - e.clientWidth); return over; }"""), 0)
        page.set_viewport_size({"width": 1280, "height": 860})

        # --- past the 1-hour limit: the advice names a length this shape really has ---
        before = clips()
        pick("Shape", "16:9")
        check("7 s fits into the hour", "⚠" not in page.locator("#vEst").inner_text())
        pick("Length", "10 s")
        check("10 s is past it", "⚠" in page.locator("#vEst").inner_text())
        page.locator("#vGo").click()
        page.locator("#toasts").get_by_text("Click again to start it anyway").wait_for(timeout=5000)
        check("the advice names a length the smaller size has", "At 480p and 4 steps, 8 s should fit." in page.locator("#toasts").inner_text())
        check("the first click only warns", clips(), before)

        # --- unloaded again, as when the queue needs the room: the tab goes on offering what the model has ---
        load(False)
        open_video()
        check("the shapes stay while the model isn't loaded", options("Shape"), ["1:1", "4:3", "3:4", "16:9", "9:16"])
        check("the choice stays too", (picked("Shape"), picked("Resolution"), picked("Length")), (["16:9"], ["768p"], ["10 s"]))

        # --- the older package knows no frame counts: whole seconds up to 7, in two shapes ---
        fake.state.flags["video_grid"] = False
        load(True)
        open_video()
        page.wait_for_function(f"() => typeof S.modelInfo[{fake_tiiny.VIDEO!r}] === 'object'", timeout=10000)
        check("shapes of the older package", options("Shape"), ["16:9", "9:16"])
        pick("Resolution", "480p")
        check("lengths of the older package", options("Length"), ["2 s", "3 s", "5 s", "7 s"])
        pick("Length", "3 s")
        page.locator("#vPanel summary", has_text="Advanced").click()
        pick("Steps", "7")
        open_video()
        make("UI TEST an older package")
        asked = {"size": "832x480", "frames": None, "seconds": "3", "steps": 7}
        check("the older package is asked in seconds, with the steps picked before the page was reloaded", clips()[-1], asked)
        load(False)
        make("UI TEST an older package that isn't loaded")
        check("unloading it with the tab open changes nothing", clips()[-1], asked)
        estimates(("832x480", 2, 435), ("832x480", 7, 737), ("1344x768", 5, 1916))
finally:
    srv.stop()
    fake.shutdown()
    shutil.rmtree(data, ignore_errors=True)
for e in dict.fromkeys(js_errors):
    print("JS error: " + e)
good = all(ok) and not js_errors
print(f"{'ALL PASS' if good else 'SOME FAILED'} ({len(ok)} checks, {kind} server, {len(js_errors)} JavaScript errors)")
sys.exit(0 if good else 1)
