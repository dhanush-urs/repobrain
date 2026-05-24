content = open("apps/api/app/services/ingestion_service.py").read()
import re
content = re.sub(r'def ingest_file_inventory\(self, repository: Repository, repo_root: Path\) -> int:',
                 'def ingest_file_inventory(self, payload: "IngestRequest", repository: Repository, repo_root: Path) -> int:',
                 content)

open("apps/api/app/services/ingestion_service.py", "w").write(content)
