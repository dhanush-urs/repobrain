import sqlite3
import glob

dbs = glob.glob("**/*.db", recursive=True) + glob.glob("**/*.sqlite*", recursive=True)
repos_to_find = ["fastapi", "flask", "django", "click", "requests"]
found = False

for db_path in dbs:
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='repositories'")
        if c.fetchone():
            c.execute("SELECT id, name FROM repositories")
            repos = c.fetchall()
            repo_names = [r[1].lower() for r in repos]
            for target in repos_to_find:
                if any(target in name for name in repo_names):
                    print(f"Found {target} in {db_path}: {repos}")
                    found = True
                    break
    except Exception as e:
        pass

if not found:
    print("No target repos found in any local SQLite database.")
