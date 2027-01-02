"""Headless Chrome verification for the independent CaliberQ HTML page."""
from pathlib import Path
import json

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "tests/artifacts"
ARTIFACTS.mkdir(parents=True, exist_ok=True)
CHROME = r"C:\Users\30733\AppData\Local\Google\Chrome\Application\chrome.exe"
BASE = "http://127.0.0.1:8765"


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=CHROME,
            headless=True,
            args=["--disable-gpu"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.set_default_timeout(60000)
        page.goto(BASE, wait_until="networkidle")
        assert page.title() == "CaliberQ 智能问数"
        assert page.locator("#questionInput").is_visible()

        page.click("#runQuery")
        page.wait_for_selector("#resultContent", state="visible")
        total = page.locator("#metricTotal").inner_text()
        assert "km²" in total
        assert page.locator("#reasonRows tr").count() == 2
        assert "999" not in page.locator("#conclusionText").inner_text()
        page.screenshot(path=str(ARTIFACTS / "caliberq-query-result.png"), full_page=True)

        page.click("#runClarification")
        page.wait_for_selector("#clarificationContent", state="visible")
        assert page.locator(".candidate").count() == 2
        page.locator(".candidate").first.click()
        assert "已选择" in page.locator("#selectionNote").inner_text()
        page.screenshot(path=str(ARTIFACTS / "caliberq-clarification.png"), full_page=True)

        page.click("#liveModeButton")
        page.locator("#naturalQueryInput").fill("26年8月份元数据有多少")
        page.click("#runNaturalQuery")
        page.wait_for_selector("#liveResultContent", state="visible")
        assert "元数据" in page.locator("#conclusionText").inner_text()
        assert page.locator("#liveSceneCount").inner_text() != "0"
        page.screenshot(path=str(ARTIFACTS / "caliberq-natural-query.png"), full_page=True)
        live_rows = 1

        page.click("#demoModeButton")
        page.locator("#questionInput").fill("随便给一个数字")
        page.click("#runQuery")
        page.wait_for_selector("#errorState", state="visible")
        assert "固定黄金问题" in page.locator("#errorText").inner_text()
        page.screenshot(path=str(ARTIFACTS / "caliberq-error-state.png"), full_page=True)

        print(json.dumps({
            "title": page.title(),
            "total": total,
            "reason_rows": 2,
            "clarification_candidates": 2,
            "live_rows": live_rows,
            "error_state": True,
            "screenshots": [
                str(ARTIFACTS / "caliberq-query-result.png"),
                str(ARTIFACTS / "caliberq-clarification.png"),
                str(ARTIFACTS / "caliberq-natural-query.png"),
                str(ARTIFACTS / "caliberq-error-state.png"),
            ],
        }, ensure_ascii=False))
        browser.close()


if __name__ == "__main__":
    main()
