import re
from pathlib import Path

content = Path('apps/api/app/services/semantic_service.py').read_text()

# We need to change list(self.db.scalars(stmt).all()) to batching or yield_per, and add db.commit() in the loop.
# Let's fix the query first.
