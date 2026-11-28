"""Optional live browser (Playwright) so the audience can watch the agent read real pages."""
from __future__ import annotations

import base64

from ..config import settings


async def screenshot_pages(urls: list[str], on_shot, max_pages: int = 4) -> int:
    """Open pages headlessly, call on_shot(url, title, b64jpeg). Returns number captured. Silent if unavailable."""
    if not settings.live_browser or not urls:
        return 0
    try:
        from playwright.async_api import async_playwright
    except Exception:
        return 0
    captured = 0
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            ctx = await browser.new_context(viewport={"width": 1200, "height": 760}, user_agent=settings.user_agent)
            page = await ctx.new_page()
            for url in urls[:max_pages]:
                try:
                    await page.goto(url, timeout=15000, wait_until="domcontentloaded")
                    await page.wait_for_timeout(1200)
                    img = await page.screenshot(type="jpeg", quality=45)
                    await on_shot(url, await page.title(), base64.b64encode(img).decode())
                    captured += 1
                except Exception:
                    continue
            await browser.close()
    except Exception:
        return captured
    return captured
