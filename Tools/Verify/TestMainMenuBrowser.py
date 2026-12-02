"""Main-menu browser integration checks against a WEB_DIAGNOSTICS build.

Each restricted-data case hides the other demo directories in the browser's
in-memory filesystem. No files in Run/ are modified.
"""
import argparse
import asyncio
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from pathlib import Path
import threading

from playwright.async_api import async_playwright

STATE = "JSON.parse(Module.UTF8ToString(Module._openfodder_web_state()))"
DEMOS = ("Plus", "AmigaTheOne", "AmigaAction", "AmigaAlienLevels",
         "AmigaFormat_XMAS", "AmigaFormat_NVF", "PCFormat")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


async def check(browser, url, artifacts, only=None, startup_intro=False, audio=False):
    context = await browser.new_context(viewport={"width": 1280, "height": 1000})
    page = await context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error) + "\n" + error.stack))
    async def configure_runtime(route):
        response = await route.fetch()
        html = await response.text()
        arguments = ['--alternate-mouse', '--window']
        if not startup_intro:
            arguments.append('--skipintro')
        if not audio:
            arguments.append('--nosound')
        html, count = re.subn(r"arguments\s*:\s*\[[^]]*\]",
            "arguments: " + json.dumps(arguments), html)
        assert count == 1, "Could not configure menu-check arguments"
        if only:
            hook = """FS.mkdirTree('/HiddenData');
                FS.readdir('/Data').forEach(name => {
                    if (!['.', '..', 'Custom', ONLY].includes(name))
                        FS.rename('/Data/' + name, '/HiddenData/' + name);
                });""".replace("ONLY", json.dumps(only))
            pattern = r"removeRunDependency\(['\"]load-saves['\"]\)"
            html, count = re.subn(pattern, lambda match: hook + match.group(), html)
            assert count == 1, "Could not install restricted-data fixture"
        await route.fulfill(response=response, body=html)
    await page.route("**/OpenFodder.html", configure_runtime)
    try:
        await page.goto(url)
        await page.wait_for_function("typeof runtimeInitialized !== 'undefined' && runtimeInitialized && typeof Module._openfodder_web_state === 'function'")
        await page.wait_for_function(f"({STATE}).campaigns > 0 && !({STATE}).paletteAdjusting")
        state = await page.evaluate(STATE)
        if only:
            assert state["menuData"] == only, state
            assert state["campaigns"] == 1, state
        assert state["menuPage"] == 0 and state["menuAction"] == 0, state
        height = 200 if state["menuData"] == "PCFormat" else 225
        extra = height - 200

        async def click(x, y, hold=100):
            box = await page.locator("canvas").bounding_box()
            await page.mouse.click(box["x"] + x * box["width"] / 320,
                                   box["y"] + (y - 4) * box["height"] / height, delay=hold)
            await page.wait_for_timeout(150)

        await page.locator("canvas").screenshot(path=str(artifacts / f"{only or 'all'}-home.png"))
        # Holding the click across the transition must not launch a campaign.
        await click(160, 65 + extra // 2, hold=650)
        await page.wait_for_function(f"({STATE}).menuPage === 1 && ({STATE}).menuAction === 0")
        if not only:
            await page.locator("canvas").screenshot(path=str(artifacts / "campaigns.png"))
            await click(275, 162 + extra)
            await page.wait_for_function(f"({STATE}).menuIndex > 0 && ({STATE}).menuAction === 0")
            await click(45, 162 + extra)
            await page.wait_for_function(f"({STATE}).menuIndex === 0 && ({STATE}).menuAction === 0")
        await page.keyboard.press("Escape")
        await page.wait_for_function(f"({STATE}).menuPage === 0 && ({STATE}).menuAction === 0")
        await click(160, 183 + extra)
        await page.wait_for_function(f"({STATE}).menuPage === 2")
        await page.locator("canvas").screenshot(path=str(artifacts / f"{only or 'all'}-help.png"))
        if not only:
            await click(160, 75 + extra // 2)
            await page.wait_for_function(f"({STATE}).menuPage === 3")
            await page.keyboard.press("Escape")
            await page.wait_for_function(f"({STATE}).menuPage === 2 && ({STATE}).menuAction === 0")
        await page.keyboard.press("Escape")
        await page.wait_for_function(f"({STATE}).menuPage === 0 && ({STATE}).menuAction === 0")
        if not only:
            await click(60, 183 + extra)
            await page.wait_for_timeout(300)
            await page.keyboard.press("Escape")
            await page.wait_for_function(f"({STATE}).menuPage === 0 && ({STATE}).menuAction === 0")
            await click(160, 65 + extra // 2)
            await page.wait_for_function(f"({STATE}).menuPage === 1")
            await click(160, 61)
            await page.wait_for_function(f"({STATE}).menuData === 'Plus' && !({STATE}).inProgress", timeout=20000)
        await page.wait_for_timeout(1500)
        assert not errors, errors
        assert not await page.locator("#output").text_content(), "Unexpected missing-data warning"
        print(f"PASS: {only or 'all demos'}: startup, held click, paging/back/help, supported background", flush=True)
    except Exception:
        print("STATE", await page.evaluate(STATE), "LOG", await page.locator("#output").text_content(), "ERRORS", errors, flush=True)
        await page.screenshot(path=str(artifacts / f"{only or 'all'}-failure.png"))
        raise
    finally:
        await context.close()


async def run(args, url):
    args.artifacts.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=args.chromium,
            args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        try:
            if args.demo:
                await check(browser, url, args.artifacts, args.demo, args.startup_intro, args.audio)
            else:
                await check(browser, url, args.artifacts, startup_intro=args.startup_intro, audio=args.audio)
                for demo in DEMOS:
                    await check(browser, url, args.artifacts, demo, args.startup_intro, args.audio)
        finally:
            await browser.close()


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=root / "RunE")
    parser.add_argument("--artifacts", type=Path, default=root / "MapDumps" / "MainMenu")
    parser.add_argument("--chromium")
    parser.add_argument("--startup-intro", action="store_true", help="Exercise startup intros before the menu")
    parser.add_argument("--audio", action="store_true", help="Keep sound enabled during startup checks")
    parser.add_argument("--demo", choices=DEMOS, help="Check one restricted-data case")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(args.runtime)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        asyncio.run(run(args, f"http://127.0.0.1:{server.server_port}/OpenFodder.html"))
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
