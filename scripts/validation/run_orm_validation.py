#!/usr/bin/env python3
"""
Run ORM detection on real repositories and collect statistics.
"""
import os
import sys
import time
from pathlib import Path
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'apps' / 'api'))

from app.parsers.java_treesitter_parser import JavaTreeSitterParser
from app.parsers.python_parser import PythonParser
from app.parsers.javascript_parser import JavaScriptTreeSitterParser
from app.schemas.repository_brain import EvidenceStatus


def run_orm_detection(repo_path, repo_name):
    """Run ORM detection on a repository and return statistics."""
    start_time = time.time()
    
    stats = {
        'repo_name': repo_name,
        'files': 0,
        'symbols': 0,
        'models': 0,
        'repositories': 0,
        'database_clients': 0,
        'orm_operations': 0,
        'relationships': 0,
        'verified': 0,
        'inferred': 0,
        'unknown': 0,
        'false_positives': 0,
        'runtime': 0,
        'languages': defaultdict(int),
        'frameworks': defaultdict(int),
        'errors': [],
    }
    
    # Choose parsers based on file extensions
    java_parser = JavaTreeSitterParser()
    python_parser = PythonParser()
    js_parser = JavaScriptTreeSitterParser()
    
    for root, dirs, files in os.walk(repo_path):
        # Skip hidden directories and common non-source directories
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('node_modules', 'target', 'build', 'dist', '__pycache__', 'venv', '.venv', 'env', '.env')]
        
        for file in files:
            file_path = Path(root) / file
            rel_path = file_path.relative_to(repo_path)
            
            # Determine parser based on extension
            parser = None
            lang = None
            
            if file.endswith('.java'):
                parser = java_parser
                lang = 'java'
            elif file.endswith('.py'):
                parser = python_parser
                lang = 'python'
            elif file.endswith(('.js', '.jsx', '.ts', '.tsx', '.prisma')):
                parser = js_parser
                lang = 'javascript'
            
            if parser and parser.supports(file_path):
                stats['files'] += 1
                stats['languages'][lang] += 1
                
                try:
                    result = parser.parse(file_path, str(rel_path))
                    
                    if result.get('error'):
                        stats['errors'].append(f"{rel_path}: {result['error']}")
                        continue
                    
                    stats['symbols'] += len(result.get('symbols', []))
                    
                    orm_evidence = result.get('orm_evidence')
                    if orm_evidence:
                        models = orm_evidence.get('models', [])
                        repositories = orm_evidence.get('repositories', [])
                        database_clients = orm_evidence.get('database_clients', [])
                        queries = orm_evidence.get('queries', [])
                        raw_sql = orm_evidence.get('raw_sql', [])
                        relationships = orm_evidence.get('relationships', [])
                        
                        stats['models'] += len(models)
                        stats['repositories'] += len(repositories)
                        stats['database_clients'] += len(database_clients)
                        stats['orm_operations'] += len(queries) + len(raw_sql)
                        stats['relationships'] += len(relationships)
                        
                        for model in models:
                            prov = model.get('provenance', 'UNKNOWN')
                            if prov == 'VERIFIED':
                                stats['verified'] += 1
                            elif prov == 'INFERRED':
                                stats['inferred'] += 1
                            else:
                                stats['unknown'] += 1
                            fw = model.get('orm_framework', 'Unknown')
                            stats['frameworks'][fw] += 1
                        
                        for repo in repositories:
                            prov = repo.get('provenance', 'UNKNOWN')
                            if prov == 'VERIFIED':
                                stats['verified'] += 1
                            elif prov == 'INFERRED':
                                stats['inferred'] += 1
                            else:
                                stats['unknown'] += 1
                        
                        for client in database_clients:
                            prov = client.get('provenance', 'UNKNOWN')
                            if prov == 'VERIFIED':
                                stats['verified'] += 1
                            elif prov == 'INFERRED':
                                stats['inferred'] += 1
                            else:
                                stats['unknown'] += 1
                        
                        for query in queries:
                            prov = query.get('provenance', 'UNKNOWN')
                            if prov == 'VERIFIED':
                                stats['verified'] += 1
                            elif prov == 'INFERRED':
                                stats['inferred'] += 1
                            else:
                                stats['unknown'] += 1
                        
                        for sql in raw_sql:
                            prov = sql.get('provenance', 'UNKNOWN')
                            if prov == 'VERIFIED':
                                stats['verified'] += 1
                            elif prov == 'INFERRED':
                                stats['inferred'] += 1
                            else:
                                stats['unknown'] += 1
                        
                        for rel in relationships:
                            prov = rel.get('provenance', 'UNKNOWN')
                            if prov == 'VERIFIED':
                                stats['verified'] += 1
                            elif prov == 'INFERRED':
                                stats['inferred'] += 1
                            else:
                                stats['unknown'] += 1
                
                except Exception as e:
                    stats['errors'].append(f"{rel_path}: {str(e)}")
    
    stats['runtime'] = time.time() - start_time
    return stats


def print_stats(stats):
    """Print formatted statistics."""
    print(f"\n{'='*60}")
    print(f"Repository: {stats['repo_name']}")
    print(f"{'='*60}")
    print(f"Files processed: {stats['files']}")
    print(f"Symbols: {stats['symbols']}")
    print(f"Runtime: {stats['runtime']:.2f}s")
    print()
    print(f"Languages: {dict(stats['languages'])}")
    print(f"Frameworks: {dict(stats['frameworks'])}")
    print()
    print(f"Models/Entities: {stats['models']}")
    print(f"Repositories: {stats['repositories']}")
    print(f"Database Clients: {stats['database_clients']}")
    print(f"ORM Operations: {stats['orm_operations']}")
    print(f"Relationships: {stats['relationships']}")
    print()
    print(f"Provenance - VERIFIED: {stats['verified']}, INFERRED: {stats['inferred']}, UNKNOWN: {stats['unknown']}")
    if stats['errors']:
        print(f"Errors: {len(stats['errors'])}")
        for err in stats['errors'][:5]:
            print(f"  - {err}")
    print(f"{'='*60}\n")


def main():
    repos = {
        'Spring PetClinic': '/tmp/spring-petclinic',
        'FastAPI': '/tmp/fastapi',
        'Django': '/tmp/django',
        'Prisma Examples': '/tmp/prisma-examples',
        'TypeORM': '/tmp/typeorm',
        'Sequelize': '/tmp/sequelize',
        'Mongoose': '/tmp/mongoose',
    }
    
    all_stats = []
    
    for repo_name, repo_path in repos.items():
        if not os.path.exists(repo_path):
            print(f"Skipping {repo_name}: path not found")
            continue
        
        print(f"Processing {repo_name}...")
        stats = run_orm_detection(repo_path, repo_name)
        all_stats.append(stats)
        print_stats(stats)
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    total_files = sum(s['files'] for s in all_stats)
    total_models = sum(s['models'] for s in all_stats)
    total_repos = sum(s['repositories'] for s in all_stats)
    total_clients = sum(s['database_clients'] for s in all_stats)
    total_ops = sum(s['orm_operations'] for s in all_stats)
    total_rels = sum(s['relationships'] for s in all_stats)
    total_verified = sum(s['verified'] for s in all_stats)
    total_inferred = sum(s['inferred'] for s in all_stats)
    total_unknown = sum(s['unknown'] for s in all_stats)
    total_runtime = sum(s['runtime'] for s in all_stats)
    
    print(f"Total repositories: {len(all_stats)}")
    print(f"Total files: {total_files}")
    print(f"Total models: {total_models}")
    print(f"Total repositories: {total_repos}")
    print(f"Total database clients: {total_clients}")
    print(f"Total ORM operations: {total_ops}")
    print(f"Total relationships: {total_rels}")
    print(f"Total VERIFIED: {total_verified}")
    print(f"Total INFERRED: {total_inferred}")
    print(f"Total UNKNOWN: {total_unknown}")
    print(f"Total runtime: {total_runtime:.2f}s")
    print("="*60)


if __name__ == '__main__':
    main()