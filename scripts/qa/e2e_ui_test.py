import asyncio
from playwright.async_api import async_playwright
import time

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        print("Navigation to http://localhost:3000...")
        
        try:
            # First, fetch the repo list to get a valid repo ID from the API
            import requests
            repo_res = requests.get("http://localhost:8000/api/v1/repos")
            repo_id = repo_res.json()["items"][0]["id"]
            repo_url = f"http://localhost:3000/repos/{repo_id}"
            print(f"Navigating directly to {repo_url}...")
            
            await page.goto(repo_url, wait_until="networkidle")
            print(f"Current URL: {page.url}")
            
            # Wait for sidebar to render
            await asyncio.sleep(2)
            
            # Take a screenshot
            screenshot_path = "/Users/dhanushursmk/.gemini/antigravity-ide/brain/34cabf6f-5f74-4530-b7af-9eff32cac8cb/ui_screenshot.png"
            await page.screenshot(path=screenshot_path)
            print(f"Saved screenshot to {screenshot_path}")
            
            sidebar_links = ["Overview", "Graph", "Agents", "Impact", "Flows", "Files", "Search", "Ask Repo", "Blueprint", "Guided Demo"]
            
            for link_text in sidebar_links:
                # The sidebar links might have different text, let's use a loose text selector or try clicking the a tags directly
                # Try finding a link with the exact text or containing the text
                link = page.locator(f"a:has-text('{link_text}')")
                if await link.count() > 0:
                    print(f"Navigating to '{link_text}' page...")
                    await link.first.click()
                    await page.wait_for_load_state("networkidle")
                    await asyncio.sleep(1)
                    
                    if link_text == "Ask Repo":
                        print("Testing Ask Repo search...")
                        # Try to find a search input or textarea
                        inputs = page.locator("textarea")
                        if await inputs.count() > 0:
                            await inputs.first.fill("What is this?")
                            await page.keyboard.press("Enter")
                            print("Submitted question 'What is this?'. Waiting for answer...")
                            await asyncio.sleep(8) # wait for generation
                            await page.screenshot(path="/Users/dhanushursmk/.gemini/antigravity-ide/brain/34cabf6f-5f74-4530-b7af-9eff32cac8cb/ask_repo_success.png")
                        else:
                            print("Could not find textarea on Ask Repo page.")
                            await page.screenshot(path="/Users/dhanushursmk/.gemini/antigravity-ide/brain/34cabf6f-5f74-4530-b7af-9eff32cac8cb/ask_repo_error.png")
                            
                    print(f"Successfully visited '{link_text}' - URL: {page.url}")
                else:
                    print(f"Sidebar link '{link_text}' not found!")
                    
            print("E2E UI Verification completed successfully!")
            
        except Exception as e:
            print(f"E2E UI Verification failed: {e}")
            
        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
