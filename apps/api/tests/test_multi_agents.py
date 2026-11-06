"""
test_multi_agents.py — End-to-end multi-agent test suite.
Validates that every single agent (Pass 1, Pass 2, Pass V2, Critic, Coordinator)
runs successfully, without hanging, and produces rich, verified findings.
"""
from __future__ import annotations

import uuid
import pytest
from sqlalchemy.orm import Session

from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.models.dependency_edge import DependencyEdge

from app.agents.architecture_agent import ArchitectureAgent
from app.agents.flow_agent import FlowAgent
from app.agents.risk_agent import RiskAgent
from app.agents.test_agent import TestAgent
from app.agents.documentation_agent import DocumentationAgent
from app.agents.refactor_agent import RefactorAgent
from app.agents.onboarding_agent import OnboardingAgent
from app.agents.coordinator_agent import CoordinatorAgent

from app.agents.v2.repository_intelligence_agent import RepositoryIntelligenceAgent
from app.agents.v2.architecture_agent import ArchitectureAgentV2
from app.agents.v2.dependency_agent import DependencyAgentV2
from app.agents.v2.workflow_agent import WorkflowAgentV2
from app.agents.v2.reliability_agent import ReliabilityAgent
from app.agents.v2.security_agent import SecurityAgent
from app.agents.v2.performance_agent import PerformanceAgent
from app.agents.v2.quality_agent import QualityAgent
from app.agents.v2.critic_agent import CriticAgent
from app.agents.agent_orchestrator import AgentOrchestrator


@pytest.fixture
def sample_repo(db_session: Session) -> Repository:
    """Creates a realistic repository fixture with files and edges."""
    repo = Repository(
        id=str(uuid.uuid4()),
        name="test-service",
        full_name="example/test-service",
        repo_url="https://github.com/example/test-service",
        status="ready",
    )
    db_session.add(repo)
    db_session.flush()

    # 1. Main entrypoint
    f_main = File(
        id=str(uuid.uuid4()),
        repository_id=repo.id,
        path="app/main.py",
        language="Python",
        extension=".py",
        line_count=45,
        content="""from fastapi import FastAPI
from app.services.user_service import UserService

app = FastAPI()

@app.get("/users")
def get_users():
    return UserService().list_users()
""",
        is_vendor=False,
        is_generated=False,
        is_test=False,
    )

    # 2. Service file (High value)
    f_service = File(
        id=str(uuid.uuid4()),
        repository_id=repo.id,
        path="app/services/user_service.py",
        language="Python",
        extension=".py",
        line_count=95,
        content="""from app.db.models import User

class UserService:
    def list_users(self):
        # ORM query inside loop (N+1 anti-pattern)
        results = []
        for i in range(10):
            u = User.query.filter_by(id=i).first()
            results.append(u)
        return results

    def auth(self, password):
        # Potential password comparison issue
        if password == "secret123":
            return True
        return False
""",
        is_vendor=False,
        is_generated=False,
        is_test=False,
    )

    # 3. Model file
    f_model = File(
        id=str(uuid.uuid4()),
        repository_id=repo.id,
        path="app/db/models.py",
        language="Python",
        extension=".py",
        line_count=60,
        content="""class User:
    query = None
""",
        is_vendor=False,
        is_generated=False,
        is_test=False,
    )

    # 4. Config file
    f_config = File(
        id=str(uuid.uuid4()),
        repository_id=repo.id,
        path="requirements.txt",
        extension=".txt",
        line_count=5,
        content="fastapi==0.100.0\nuvicorn==0.23.0\npytest==7.4.0\n",
        is_vendor=False,
        is_generated=False,
        is_config=True,
    )

    # 5. Test file
    f_test = File(
        id=str(uuid.uuid4()),
        repository_id=repo.id,
        path="tests/test_main.py",
        extension=".py",
        line_count=20,
        content="""def test_main():
    assert True
""",
        is_vendor=False,
        is_generated=False,
        is_test=True,
    )

    db_session.add_all([f_main, f_service, f_model, f_config, f_test])
    db_session.flush()

    # Edges: main -> service -> model -> main (circular)
    e1 = DependencyEdge(
        id=str(uuid.uuid4()),
        repository_id=repo.id,
        source_file_id=f_main.id,
        target_file_id=f_service.id,
        edge_type="import",
        basis="import",
    )
    e2 = DependencyEdge(
        id=str(uuid.uuid4()),
        repository_id=repo.id,
        source_file_id=f_service.id,
        target_file_id=f_model.id,
        edge_type="import",
        basis="import",
    )
    e3 = DependencyEdge(
        id=str(uuid.uuid4()),
        repository_id=repo.id,
        source_file_id=f_model.id,
        target_file_id=f_main.id,
        edge_type="import",
        basis="import",
    )
    db_session.add_all([e1, e2, e3])
    db_session.commit()

    return repo


def test_pass1_deterministic_agents(db_session: Session, sample_repo: Repository):
    """Every Pass 1 agent runs without errors and produces valid output."""
    arch = ArchitectureAgent().run(sample_repo.id, db_session)
    assert arch["status"] != "error"

    flow = FlowAgent().run(sample_repo.id, db_session)
    assert flow["status"] != "error"

    risk = RiskAgent().run(sample_repo.id, db_session)
    assert risk["status"] != "error"

    test = TestAgent().run(sample_repo.id, db_session)
    assert test["status"] != "error"

    doc = DocumentationAgent().run(sample_repo.id, db_session)
    assert doc["status"] != "error"

    refactor = RefactorAgent().run(sample_repo.id, db_session)
    assert refactor["status"] != "error"

    onboarding = OnboardingAgent().run(sample_repo.id, db_session)
    assert onboarding["status"] != "error"


def test_coordinator_agent_synthesis(db_session: Session, sample_repo: Repository):
    """Coordinator synthesizes findings and computes health score."""
    arch = ArchitectureAgent().run(sample_repo.id, db_session)
    flow = FlowAgent().run(sample_repo.id, db_session)
    risk = RiskAgent().run(sample_repo.id, db_session)
    test = TestAgent().run(sample_repo.id, db_session)

    res = CoordinatorAgent().run(sample_repo.id, arch, flow, risk, test)
    assert res["health_score"] is not None
    assert 0 <= res["health_score"] <= 100
    assert len(res["recommendations"]) > 0


def test_pass_v2_specialized_agents(db_session: Session, sample_repo: Repository):
    """Every V2 agent runs successfully and produces findings backed by evidence."""
    v2_classes = [
        RepositoryIntelligenceAgent,
        ArchitectureAgentV2,
        DependencyAgentV2,
        WorkflowAgentV2,
        ReliabilityAgent,
        SecurityAgent,
        PerformanceAgent,
        QualityAgent,
    ]

    for cls in v2_classes:
        agent = cls()
        result = agent.run(sample_repo.id, db_session)
        assert result["status"] == "completed", f"{cls.__name__} status was {result.get('status')}"
        findings = result.get("findings", [])
        assert len(findings) > 0, f"{cls.__name__} returned 0 findings"
        # Validate that each finding has evidence
        for f in findings:
            assert f.get("finding")
            assert f.get("severity") in ("critical", "high", "medium", "low", "info")
            assert len(f.get("evidence", [])) > 0


def test_critic_agent_verification(db_session: Session, sample_repo: Repository):
    """CriticAgent verifies evidence against actual DB file records."""
    sec_result = SecurityAgent().run(sample_repo.id, db_session)
    perf_result = PerformanceAgent().run(sample_repo.id, db_session)

    # Rebuild finding objects for critic
    from app.agents.v2.evidence import Evidence, Finding
    all_findings = {}
    for name, res in [("security", sec_result), ("performance", perf_result)]:
        flist = []
        for fd in res.get("findings", []):
            ev_list = [
                Evidence(
                    file=e.get("file", ""),
                    start_line=e.get("start_line", 1),
                    end_line=e.get("end_line", 1),
                    source_excerpt=e.get("source_excerpt"),
                    reason=e.get("reason", ""),
                )
                for e in fd.get("evidence", [])
            ]
            flist.append(Finding(
                agent=fd.get("agent", name),
                finding=fd.get("finding", ""),
                severity=fd.get("severity", "low"),
                evidence=ev_list,
                impact=fd.get("impact", ""),
                recommendation=fd.get("recommendation", ""),
                tags=fd.get("tags", []),
            ))
        all_findings[name] = flist

    critic_res = CriticAgent().verify(all_findings, db_session, sample_repo.id)
    assert critic_res["status"] == "completed"
    assert critic_res["verified_count"] > 0


def test_agent_orchestrator_e2e(db_session: Session, sample_repo: Repository):
    """Orchestrator runs all passes, debate, V2 agents, and critic."""
    orchestrator = AgentOrchestrator(db_session)
    res = orchestrator.run(sample_repo.id)

    assert res["status"] == "completed"
    assert "agents" in res
    assert "refined_agents" in res
    assert "coordinator" in res
    assert res["coordinator"]["health_score"] is not None
    assert 0 <= res["coordinator"]["health_score"] <= 100

    assert "agents_v2" in res
    v2_results = res["agents_v2"]
    for agent_name in [
        "repository", "architecture", "dependency", "workflow",
        "reliability", "security", "performance", "quality"
    ]:
        assert agent_name in v2_results
        assert v2_results[agent_name]["status"] == "completed"
        assert len(v2_results[agent_name].get("findings", [])) > 0

    assert "critic" in res
    assert res["critic"]["status"] == "completed"
    assert res["critic"]["verified_count"] > 0

