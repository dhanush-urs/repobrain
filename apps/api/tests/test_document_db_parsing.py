import pytest
from app.services.blueprint_service import BlueprintService

def test_analyze_database_firestore():
    service = BlueprintService(db=None)
    
    # Mock context mimicking a Firestore codebase
    ctx = {
        "content_map": {
            "f1": "import firebase_admin\nfrom firebase_admin import firestore\ndb = firestore.client()\nusers_ref = db.collection('users')\n",
            "f2": "db.collection('products').add({'name': 'laptop'})"
        },
        "path_map": {
            "f1": "services/auth.py",
            "f2": "services/inventory.py"
        },
        "combined_content": "firebase_admin firestore collection users products",
        "all_paths_blob": "services/auth.py services/inventory.py"
    }
    
    result = service._analyze_database(ctx)
    
    assert result["db_type"] == "Firebase Firestore"
    assert result["db_paradigm"] == "Document"
    assert result["total_collections"] == 2
    
    # Verify entity diagram formatting for Document DB
    assert "Database:\nFirebase Firestore" in result["entity_diagram"]
    assert "Schema model:\nDocument database" in result["entity_diagram"]
    assert "`users`" in result["entity_diagram"]
    assert "`products`" in result["entity_diagram"]
    
def test_analyze_database_redis():
    service = BlueprintService(db=None)
    
    # Mock context mimicking a Redis codebase
    ctx = {
        "content_map": {
            "f1": "import redis\nr = redis.Redis(host='localhost', port=6379, db=0)\nr.set('foo', 'bar')"
        },
        "path_map": {
            "f1": "services/cache.py"
        },
        "combined_content": "import redis r set foo bar",
        "all_paths_blob": "services/cache.py"
    }
    
    result = service._analyze_database(ctx)
    
    assert result["db_type"] == "Redis"
    assert result["db_paradigm"] == "Key-Value"
    assert result["total_collections"] == 0
    assert result["total_tables"] == 0
    
    # Verify entity diagram formatting for Key-Value
    assert "Schema is dynamic/unstructured" in result["entity_diagram"]
