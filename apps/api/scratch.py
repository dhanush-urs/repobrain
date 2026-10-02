import sys
from pathlib import Path

sys.path.append("/Users/dhanushursmk/Documents/Repo/repobrain/apps/api")
from app.utils.file_utils import iter_repo_files

path = Path("/Users/dhanushursmk/Documents/Repo/repobrain")
files = list(iter_repo_files(path))
print("Found files:", len(files))
