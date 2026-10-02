import sys
import os
from app.db.session import SessionLocal
from app.services.graph_builder_v2 import GraphBuilderV2
from app.graph.neo4j_sync_service import GraphService
from app.db.models import Repository

db = SessionLocal()
neo4j_service = GraphService(db)
repos = db.query(Repository).all()
for repo in repos:
    print(f"Rebuilding SQL graph for {repo.name}...")
    builder = GraphBuilderV2(db)
    builder.build_graph(repo.id)
    print(f"Syncing Neo4j for {repo.name}...")
    neo4j_service.sync_repository_graph(repo)
print("Done.")
