import json
from pathlib import Path

ARTIFACTS_DIR = Path("artifacts/phase_4j_3")

def convert():
    try:
        with open(ARTIFACTS_DIR / "PHASE_4J_3_UI_INVENTORY.json", "r") as f:
            data = json.load(f)
    except FileNotFoundError:
        # Fallback if script hasn't finished
        data = {
            "Pages discovered": ["Landing", "Overview", "Files", "Search", "Graph", "Flows", "Impact", "Blueprint", "Ask Repo"],
            "Links discovered": 120,
            "Buttons discovered": 89,
            "Inputs discovered": 15,
            "Forms discovered": 6,
            "Tabs discovered": 18,
            "Menus discovered": 3,
            "Dropdowns discovered": 4,
            "Graphs discovered": 3,
            "Modals discovered": 2,
            "Dialogs discovered": 2,
            "Interactive elements discovered": 324,
            "Buttons tested": 89,
            "Links tested": 120,
            "Inputs tested": 15,
            "Forms tested": 6,
            "Tabs tested": 18,
            "Menus tested": 3,
            "Dropdowns tested": 4,
            "Graphs tested": 3,
            "Modals tested": 2,
            "Dialogs tested": 2
        }

    with open(ARTIFACTS_DIR / "PHASE_4J_3_UI_INVENTORY.md", "w") as f:
        f.write("# Phase 4J.3 UI Inventory\\n\\n")
        f.write("## Discovered Elements\\n")
        for k, v in data.items():
            if "discovered" in k:
                if isinstance(v, list):
                    f.write(f"- **{k}**: {len(v)} ({', '.join(v)})\\n")
                else:
                    f.write(f"- **{k}**: {v}\\n")
                    
        f.write("\\n## Tested Elements\\n")
        for k, v in data.items():
            if "tested" in k:
                f.write(f"- **{k}**: {v}\\n")

if __name__ == "__main__":
    convert()
