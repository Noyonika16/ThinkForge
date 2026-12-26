"""Starts headless Chromium, for pages that need JavaScript and for PDF export."""
import asyncio
import os
import sys

from playwright.async_api import async_playwright


def use_browser(task):
    """Run the coroutine function task(browser) and return its result."""
    async def main():
        async with async_playwright() as p:
            browser = await p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
            try:
                return await task(browser)
            finally:
                await browser.close()

    # On Windows, only this event loop can start Chromium.
    loop = asyncio.ProactorEventLoop if sys.platform == "win32" else None
    with asyncio.Runner(loop_factory=loop) as runner:
        return runner.run(main())
