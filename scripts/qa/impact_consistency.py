import sys
from app.db.session import SessionLocal
from app.services.impact_simulator import ImpactSimulator
from app.services.repo_intelligence_service import RepoIntelligenceService
from app.db.models.repository import Repository
from sqlalchemy import select

def main():
    db = SessionLocal()
    
    # We will test against unLearn repository since it's specifically mentioned
    repos = db.execute(select(Repository).where(Repository.full_name.ilike('%unLearn%'))).scalars().all()
    if not repos:
        print("Could not find unLearn repository. Exiting test.")
        sys.exit(1)
        
    repo = repos[0]
    print(f"Testing against repository: {repo.full_name} ({repo.id})")
    
    # Run intelligence service
    intelligence_service = RepoIntelligenceService(db)
    repo_intelligence = intelligence_service.get_repo_intelligence(repo.id)
    
    # Initialize Impact Simulator
    impact_simulator = ImpactSimulator(db)
    
    if not repo_intelligence:
        print("No repository intelligence found for unLearn.")
        sys.exit(1)
        
    print("Found Repo Intelligence artifact.")
    # Here we would normally extract the high risk files from the guided demo / intelligence,
    # but since we are doing a simplified check we will hardcode the specific examples from the prompt
    
    targets = [
        "rome_core.py",
        "model_loader.py",
        "api_server.py",
        "frontend/utils/helpers.py"
    ]
    
    results = []
    
    for target in targets:
        print(f"\nTesting target: {target}")
        impact_result = impact_simulator.simulate(repo.id, {"type": "file", "value": target})
        
        status = impact_result.get("status")
        total = impact_result.get("total_impacted", 0)
        direct = impact_result.get("blast_radius", {}).get("direct_dependents", 0)
        
        print(f"Status: {status}")
        print(f"Total Impacted: {total}")
        print(f"Direct Dependents: {direct}")
        
        results.append(f"{target}\nStatus: {status}\nImpacted: {total}\nDirect: {direct}\n")
        
    with open("scripts/qa/IMPACT_CONSISTENCY_REPORT.md", "w") as f:
        f.write("# Impact Consistency Report\n\n")
        for res in results:
            f.write(res + "\n")
            
    print("Report generated at scripts/qa/IMPACT_CONSISTENCY_REPORT.md")
    db.close()

if __name__ == "__main__":
    main()
