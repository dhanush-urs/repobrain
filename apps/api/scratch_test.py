import asyncio
from sqlalchemy.orm import Session
from app.db.session import SessionLocal
from app.db.models.repository import Repository
from app.agents.agent_orchestrator import AgentOrchestrator
import logging

logging.basicConfig(level=logging.INFO)

def run_test():
    db: Session = SessionLocal()
    repo = db.query(Repository).filter(Repository.name.like('%unLearn%')).first()
    if not repo:
        print("unLearn repo not found in DB.")
        return

    print(f"Running agents on repo: {repo.id}")
    orchestrator = AgentOrchestrator(db)
    result = orchestrator.run(repo.id)
    
    # We care about the v2 findings
    v2_stats = result.get("agents_v2", {})
    findings = []
    for agent_name, agent_result in v2_stats.items():
        findings.extend(agent_result.get("findings", []))

    print(f"Total findings: {len(findings)}")
    
    critic_stats = result.get("critic", {})
    print(f"Critic Stats: {critic_stats}")
    
    # Check for unverified/rejected findings
    for f in findings:
        verified_status = f.get("verified", "UNVERIFIED")
        if verified_status not in ["VERIFIED", "verified"]:
            print(f"Finding not verified: {f.get('finding')} - Status: {verified_status}")
        else:
            print(f"Finding VERIFIED: {f.get('finding')}")

if __name__ == "__main__":
    run_test()
