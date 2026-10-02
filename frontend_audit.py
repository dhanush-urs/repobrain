import os
import json
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

# Repositories to test
REPOS = [
    {"name": "expressjs/express", "url": "https://github.com/expressjs/express", "lang": "JavaScript"},
    {"name": "pallets/flask", "url": "https://github.com/pallets/flask", "lang": "Python"},
    {"name": "square/okhttp", "url": "https://github.com/square/okhttp", "lang": "Java"}
]

FRONTEND_URL = "http://localhost:3000"
ARTIFACTS_DIR = Path("artifacts/phase_4j_3")
SCREENSHOTS_DIR = ARTIFACTS_DIR / "screenshots"

def setup_dirs():
    os.makedirs(ARTIFACTS_DIR, exist_ok=True)
    for repo in REPOS:
        repo_name = repo["name"].replace("/", "_")
        for category in ["landing", "create_repo", "status", "overview", "files", "architecture", "api", "graph", "blueprint", "search", "ask_repo", "errors", "responsive"]:
            os.makedirs(SCREENSHOTS_DIR / repo_name / category, exist_ok=True)

def audit_repo(page, repo):
    repo_name_safe = repo["name"].replace("/", "_")
    base_ss = SCREENSHOTS_DIR / repo_name_safe
    
    print(f"\\n--- Auditing {repo['name']} ---")
    
    # A. LANDING PAGE
    page.goto(FRONTEND_URL)
    page.wait_for_load_state("networkidle")
    page.screenshot(path=str(base_ss / "landing" / "01-landing-loaded.png"), full_page=True)
    
    # B. CREATE / ADD REPOSITORY
    # Try empty
    try:
        page.get_by_role("button", name="Analyze").click()
        page.screenshot(path=str(base_ss / "create_repo" / "01-empty-submit.png"))
    except:
        pass
        
    # Valid
    page.get_by_placeholder("https://github.com/owner/repo").fill(repo["url"])
    page.screenshot(path=str(base_ss / "create_repo" / "02-filled.png"))
    page.get_by_role("button", name="Analyze").click()
    
    # C. REPOSITORY STATUS
    print(f"Waiting for indexing of {repo['name']}...")
    
    # Poll for completion. We take screenshots during loading.
    for i in range(20):
        time.sleep(3)
        page.screenshot(path=str(base_ss / "status" / f"loading-{i}.png"))
        # Check if we reached overview (e.g. looking for "Overview" tab)
        if page.get_by_role("tab", name="Overview").is_visible() or page.get_by_text("Files").is_visible():
            print(f"Indexing completed for {repo['name']}.")
            break
        # Check for errors
        if page.get_by_text("Failed").is_visible() or page.get_by_text("Error").is_visible():
            print(f"Indexing failed for {repo['name']}.")
            page.screenshot(path=str(base_ss / "errors" / "indexing-error.png"))
            return
            
    # D. OVERVIEW PAGE
    page.screenshot(path=str(base_ss / "overview" / "01-overview-loaded.png"), full_page=True)
    
    # E. FILE EXPLORER
    if page.get_by_role("tab", name="Files").is_visible():
        page.get_by_role("tab", name="Files").click()
        page.wait_for_load_state("networkidle")
        page.screenshot(path=str(base_ss / "files" / "01-files-loaded.png"))
        
        # Try to click a file
        file_items = page.locator(".file-item, [role='treeitem']")
        if file_items.count() > 0:
            file_items.first.click()
            time.sleep(1)
            page.screenshot(path=str(base_ss / "files" / "02-file-selected.png"))
            
    # G. ARCHITECTURE / GRAPH
    if page.get_by_role("tab", name="Architecture").is_visible() or page.get_by_text("Graph").is_visible():
        try:
            tab = page.get_by_role("tab", name="Architecture")
            if not tab.is_visible():
                tab = page.get_by_text("Graph").first
            tab.click()
            time.sleep(3)
            page.screenshot(path=str(base_ss / "architecture" / "01-graph-loaded.png"))
        except:
            print("Could not click Architecture tab")

    # L. ASK REPO
    if page.get_by_role("tab", name="Ask").is_visible() or page.get_by_text("Chat").is_visible():
        try:
            tab = page.get_by_role("tab", name="Ask")
            if not tab.is_visible():
                tab = page.get_by_text("Chat").first
            tab.click()
            time.sleep(1)
            
            # Ask questions
            questions = [
                ("What does this repository do?", "basic"),
                ("How does the main execution flow work?", "workflow"),
                ("Where is the payment service?", "adversarial")
            ]
            
            for q_text, q_type in questions:
                input_box = page.get_by_placeholder("Ask a question...")
                if input_box.is_visible():
                    input_box.fill(q_text)
                    page.keyboard.press("Enter")
                    time.sleep(5) # wait for response
                    page.screenshot(path=str(base_ss / "ask_repo" / f"01-{q_type}-answer.png"))
        except:
            print("Ask Repo failed or not found")
            
    # J. BLUEPRINT
    if page.get_by_role("tab", name="Blueprint").is_visible():
        try:
            page.get_by_role("tab", name="Blueprint").click()
            time.sleep(2)
            page.screenshot(path=str(base_ss / "blueprint" / "01-blueprint.png"), full_page=True)
        except:
            pass

    print(f"Finished auditing {repo['name']}.")

def run_audit():
    setup_dirs()
    print("Starting Playwright Audit...")
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(viewport={'width': 1920, 'height': 1080})
        page = context.new_page()
        
        # Test if frontend is up
        try:
            page.goto(FRONTEND_URL)
        except Exception as e:
            print(f"Frontend not reachable at {FRONTEND_URL}: {e}")
            return
            
        for repo in REPOS:
            try:
                audit_repo(page, repo)
            except Exception as e:
                print(f"Error during audit of {repo['name']}: {e}")
                
        # Responsive check for last repo
        print("Testing responsive layouts...")
        viewports = [
            ("laptop", 1440, 900),
            ("tablet", 1024, 768),
            ("mobile", 390, 844)
        ]
        
        for name, w, h in viewports:
            page.set_viewport_size({"width": w, "height": h})
            time.sleep(1)
            repo_name_safe = REPOS[-1]["name"].replace("/", "_")
            page.screenshot(path=str(SCREENSHOTS_DIR / repo_name_safe / "responsive" / f"{name}.png"))
            
        browser.close()
        
    print("Audit Complete. Screenshots saved.")

if __name__ == "__main__":
    run_audit()
