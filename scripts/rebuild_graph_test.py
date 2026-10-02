import sys
import os
sys.path.insert(0, os.path.abspath('apps/api'))
from app.db.session import SessionLocal
from app.services.graph_builder_v2 import GraphBuilderV2
from app.services.neo4j_service import neo4j_service
from app.db.models import Repository

db = SessionLocal()
repos = db.query(Repository).all()
for repo in repos:
    print(f"Rebuilding graph for {repo.name}...")
    builder = GraphBuilderV2(db, neo4j_service)
    builder.build_graph(repo.id)
    neo4j_service.build_graph(db, repo.id)
print("Done.")
