"""
Repository Brain Service

Deterministic composition of existing intelligence services into a unified
Repository Brain. The graph constructs the brain; the LLM only explains
verified flows.
"""
import logging
import time
from typing import Any, List, Optional
from uuid import uuid4

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.db.models.file import File
from app.db.models.repository import Repository
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.db.models.dependency_edge import DependencyEdge

from app.services.overview_insights_service import OverviewInsightsService
from app.services.flow_tracer import FlowTracer, trace_flow
from app.services.impact_analyzer import ImpactAnalyzer, analyze_impact
from app.services.impact_reverse_index import impact_reverse_index_factory
from app.services.graph_service import GraphService
from app.services.symbol_graph import SymbolGraphBuilder, build_symbol_graph
from app.services.archetype_service import ArchetypeService
from app.services.entrypoint_service import EntrypointService
from app.services.repo_classifier import RepoClassifier
from app.schemas.repository_brain import (
    BuildBrainRequest,
    BuildBrainResponse,
    RepositoryBrain,
    RepositoryIdentity,
    SystemTypeEvidence,
    TechnologyEvidence,
    APIEvidence,
    ArchitectureEvidence,
    DomainEvidence,
    SymbolEvidence,
    FlowEvidence,
    ImpactEvidence,
    DatabaseEvidence,
    DependencyEvidence,
    ConfigurationEvidence,
    READMEClaim,
    ProvenancedValue,
    EvidenceRef,
    EvidenceStatus,
    EvidenceSourceType,
    TechnologyItem,
    APIEndpointEvidence,
    ArchitectureItem,
    SystemTypeItem,
    DomainItem,
    FlowPath,
    FlowEdgeEvidence,
    FlowBoundary,
    SymbolEvidence,
    FlowEvidence as FlowEvidenceSchema,
    ImpactEvidence as ImpactEvidenceSchema,
    DatabaseEvidence,
    DependencyEvidence,
    ConfigurationEvidence,
    READMEClaim,
    RepositoryIdentity,
    DatabaseItem,
    DependencyItem,
    ConfigurationItem,
    READMEClaim,
    TechnologyEvidence,
    APIEvidence,
    ArchitectureEvidence,
    DomainEvidence,
    SymbolEvidence,
    FlowEvidence as FlowEvidenceSchema,
    ImpactEvidence as ImpactEvidenceSchema,
    DatabaseEvidence,
    DependencyEvidence,
    ConfigurationEvidence,
    READMEClaim,
)

logger = logging.getLogger(__name__)


class RepositoryBrainService:
    """
    Orchestrates existing intelligence services to build a deterministic,
    evidence-backed Repository Brain.
    """

    def __init__(self, db: Session):
        self.db = db
        self.overview_service = OverviewInsightsService(db)
        self.flow_tracer = FlowTracer(db)
        self.impact_analyzer = ImpactAnalyzer(db)
        self.graph_service = GraphService(db)
        self.symbol_graph_builder = SymbolGraphBuilder(db)
        self.archetype_service = ArchetypeService(db)
        self.entrypoint_service = EntrypointService(db)
        self.repo_classifier = RepoClassifier(db)

    def build_brain(self, request: BuildBrainRequest) -> BuildBrainResponse:
        """
        Main entry point to build the Repository Brain.

        Args:
            request: BuildBrainRequest with repository_id and options

        Returns:
            BuildBrainResponse with the complete RepositoryBrain
        """
        start_time = time.monotonic()
        warnings: List[str] = []

        repo = self.db.get(Repository, request.repository_id)
        if not repo:
            return BuildBrainResponse(
                brain=RepositoryBrain(),
                build_time_ms=0,
                warnings=["Repository not found"]
            )

        # Build all evidence components
        identity = self._build_identity(request.repository_id)
        system_type = self._build_system_type(request.repository_id)
        technology = self._build_technology_evidence(request.repository_id)
        apis = self._build_api_evidence(request.repository_id)
        architecture = self._build_architecture_evidence(request.repository_id)
        domains = self._build_domain_evidence(request.repository_id)
        symbols = self._build_symbol_evidence(request.repository_id)
        flows = self._build_flow_evidence(request.repository_id, request.max_depth, request.include_inferred) if request.include_flows else None
        impact = self._build_impact_evidence(request.repository_id, request.max_depth, request.include_inferred) if request.include_impact else None
        database = self._build_database_evidence(request.repository_id) if request.include_database else None
        dependencies = self._build_dependency_evidence(request.repository_id) if request.include_dependencies else None
        configuration = self._build_configuration_evidence(request.repository_id) if request.include_configuration else None
        readme_claims = self._extract_readme_claims(request.repository_id) if request.include_readme_claims else []

        # Build provenance notes (README vs implementation discrepancies)
        provenance_notes = self._compare_readme_vs_implementation(request.repository_id, readme_claims)

        brain = RepositoryBrain(
            identity=identity,
            system_type=system_type,
            technology=technology,
            apis=apis,
            architecture=architecture,
            domains=domains,
            symbols=symbols,
            flows=flows,
            impact=impact,
            database=database,
            dependencies=dependencies,
            configuration=configuration,
            readme_claims=readme_claims,
            provenance_notes=provenance_notes,
        )

        elapsed_ms = int((time.monotonic() - start_time) * 1000)

        return BuildBrainResponse(
            brain=brain,
            build_time_ms=elapsed_ms,
            warnings=warnings,
        )

    # ===== Identity =====

    def _build_identity(self, repository_id: str) -> Optional[RepositoryIdentity]:
        """Build repository identity from existing metadata."""
        repo = self.db.get(Repository, repository_id)
        if not repo:
            return None

        lang_rows = self.db.execute(
            select(File.language, func.count(File.id))
            .where(
                File.repository_id == repository_id,
                File.language.isnot(None),
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
            .group_by(File.language)
            .order_by(func.count(File.id).desc())
            .limit(5)
        ).all()
        langs = [f"{lang} ({cnt})" for lang, cnt in lang_rows]

        total_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
        ) or 0

        source_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
                File.file_kind != "test",
            )
        ) or 0

        test_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.file_kind == "test",
            )
        ) or 0

        config_files = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.file_kind == "config",
            )
        ) or 0

        # Find manifests
        manifest_files = self.db.execute(
            select(File.path).where(
                File.repository_id == repository_id,
                File.path.in_(["package.json", "requirements.txt", "pyproject.toml", "pom.xml", "build.gradle", "Cargo.toml", "go.mod"]),
            )
        ).scalars().all()

        readme_present = self.db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repository_id,
                File.path.ilike("%readme%"),
            )
        ) or 0

        return RepositoryIdentity(
            repository_id=repository_id,
            name=repo.name or repo.repo_url,
            url=repo.repo_url,
            primary_languages=[lang.split(" ")[0] for lang in langs],
            total_files=total_files,
            source_files=source_files,
            test_files=test_files,
            config_files=config_files,
            manifests=manifest_files,
            readme_present=readme_present > 0,
        )

    # ===== System Type =====

    def _build_system_type(self, repository_id: str) -> Optional[SystemTypeEvidence]:
        """Get system type from CanonicalIntelligenceService (consistent with Overview & Guided Demo)."""
        try:
            from app.services.canonical_intelligence import build_canonical_intelligence
            ci = build_canonical_intelligence(self.db, repository_id)
            cl = ci["classification"]
            return SystemTypeEvidence(
                type=cl.get("repository_type", "UNKNOWN"),
                confidence=cl.get("confidence", 0),
                evidence=[
                    EvidenceRef(
                        source_type="overview_insights",
                        file=None,
                        basis=ev,
                        details=f"type={cl.get('repository_type')}, pattern={cl.get('architecture_pattern')}",
                    )
                    for ev in (cl.get("evidence") or ["Canonical structural analysis"])[:4]
                ],
                alternatives=[],
            )
        except Exception as e:
            logger.warning(f"System type detection failed: {e}")
            return SystemTypeEvidence(type="UNKNOWN", confidence=0, evidence=[])

    # ===== Technology =====

    def _build_technology_evidence(self, repository_id: str) -> TechnologyEvidence:
        """Build technology evidence from CanonicalIntelligenceService (zero unverified/doc-only leaks)."""
        tech = TechnologyEvidence()
        try:
            from app.services.canonical_intelligence import build_canonical_intelligence
            ci = build_canonical_intelligence(self.db, repository_id)
            for lang_info in ci["metrics"].get("programming_languages", []):
                tech.add_language(
                    name=lang_info["name"],
                    status=EvidenceStatus.VERIFIED,
                    evidence=[EvidenceRef(
                        source_type="overview_insights",
                        file="canonical_metrics",
                        basis=f"Programming language across {lang_info['count']} source/test file(s) ({lang_info['percentage']}%)",
                    )],
                    version=None,
                )
            for t in ci.get("technologies", []):
                usage = t["usage_status"]
                if usage == "CONFIGURED_DEFAULT":
                    # Never promote unused URL default string to active technology
                    continue
                status = EvidenceStatus.VERIFIED if t["verification_status"] == "STATIC_VERIFIED" else EvidenceStatus.INFERRED
                ev_refs = [
                    EvidenceRef(
                        source_type="import" if usage == "ACTIVE_SOURCE" else "manifest",
                        file=e.get("file"),
                        line=e.get("line"),
                        basis=f"{t['category']} ({usage}): {(e.get('excerpt') or '')[:100]}",
                    )
                    for e in (t.get("evidence") or [])[:3]
                ]
                cat = t["category"]
                if cat == "database_engine":
                    tech.add_database(name=t["name"], status=status, evidence=ev_refs, version=None)
                elif cat == "orm":
                    tech.orms.append(
                        __import__("app.schemas.repository_brain", fromlist=["TechnologyItem"]).TechnologyItem(
                            name=t["name"], category="orm", status=status, evidence=ev_refs, version=None
                        )
                    )
                elif cat in ("cache", "message_broker"):
                    tech.queues.append(
                        __import__("app.schemas.repository_brain", fromlist=["TechnologyItem"]).TechnologyItem(
                            name=t["name"], category=cat, status=status, evidence=ev_refs, version=None
                        )
                    )
                elif cat == "ai_provider":
                    tech.ai_ml.append(
                        __import__("app.schemas.repository_brain", fromlist=["TechnologyItem"]).TechnologyItem(
                            name=t["name"], category=cat, status=status, evidence=ev_refs, version=None
                        )
                    )
                elif cat == "testing_framework":
                    tech.testing_frameworks.append(
                        __import__("app.schemas.repository_brain", fromlist=["TechnologyItem"]).TechnologyItem(
                            name=t["name"], category="testing_framework", status=status, evidence=ev_refs, version=None
                        )
                    )
                else:
                    fw_cat = "application_framework" if cat in ("backend_framework", "frontend_framework") else "framework_support"
                    tier = 1 if cat in ("backend_framework", "frontend_framework", "workflow_orchestration") else 2
                    tech.add_framework(
                        name=t["name"],
                        status=status,
                        evidence=ev_refs,
                        version=None,
                        framework_category=fw_cat,
                        evidence_tier=tier,
                    )
            return tech
        except Exception as e:
            logger.warning("Canonical technology evidence failed: %s", e)
            return tech

    # ===== API Evidence =====

    def _build_api_evidence(self, repository_id: str) -> Optional[APIEvidence]:
        """Build API evidence from canonical route inventory (real framework, real file:line, proxy metadata)."""
        api_evidence = APIEvidence()
        try:
            from app.services.canonical_intelligence import build_canonical_intelligence
            ci = build_canonical_intelligence(self.db, repository_id)
            for r in ci.get("routes", {}).get("routes", []):
                ev_refs = [
                    EvidenceRef(
                        source_type="ast",
                        file=ev.get("file"),
                        line=ev.get("start_line"),
                        line_end=ev.get("end_line"),
                        basis=ev.get("type", "route_declaration"),
                        details=(ev.get("excerpt") or "")[:160],
                    )
                    for ev in (r.get("evidence") or [])
                ]
                fw_label = r.get("framework") or "HTTP"
                if r.get("route_category") == "frontend_proxy":
                    fw_label = f"{fw_label} (Proxy)"
                api_evidence.add_endpoint(
                    method=r["method"],
                    path=r["effective_path"],
                    handler_symbol=r.get("handler"),
                    handler_file=r.get("file_path"),
                    handler_line=r.get("start_line"),
                    framework=fw_label,
                    status=EvidenceStatus.VERIFIED if r.get("verification_status") == "STATIC_VERIFIED" else EvidenceStatus.INFERRED,
                    evidence=ev_refs,
                )
        except Exception as e:
            logger.warning(f"API evidence extraction failed: {e}")

        return api_evidence if api_evidence.total_endpoints > 0 else None

    # ===== Architecture =====

    def _build_architecture_evidence(self, repository_id: str) -> ArchitectureEvidence:
        """Build architecture evidence from CanonicalIntelligenceService."""
        arch = ArchitectureEvidence()
        try:
            from app.services.canonical_intelligence import build_canonical_intelligence
            ci = build_canonical_intelligence(self.db, repository_id)
            cl = ci["classification"]
            pattern = cl.get("architecture_pattern", "UNKNOWN")
            confidence = cl.get("confidence", 0)
            evidence = [
                EvidenceRef(source_type="architecture_detector", file=None, basis=ev)
                for ev in (cl.get("evidence") or [])
            ]
            top_dirs = sorted({
                r.split("/")[0]
                for r in (
                    [e["path"] for e in (ci["entrypoints"].get("candidates") or [])]
                    + [rt["file_path"] for rt in (ci["routes"].get("routes") or [])]
                )
                if "/" in r
            })[:10]
            arch.set_pattern(pattern, confidence, evidence, [], top_dirs)
        except Exception as e:
            logger.warning(f"Architecture detection failed: {e}")
        return arch

    # ===== Domains =====

    def _build_domain_evidence(self, repository_id: str) -> DomainEvidence:
        """Build domain evidence from RepoClassifier."""
        domains = DomainEvidence()

        try:
            classification = self.repo_classifier.classify(repository_id)
            for domain in classification.get("domain_modules", []):
                name = domain.get("name", "")
                confidence = domain.get("confidence", 0)
                signal_strength = domain.get("signal_strength", 0)

                # Get files and symbols for this domain
                domain_files = []
                domain_symbols = []
                # We could query for files/symbols matching domain name
                # For now, use the classification evidence
                evidence = [EvidenceRef(
                    source_type="repo_classifier",
                    file="domain_extraction",
                    basis=f"Domain detected from routes/service names: {domain.get('evidence', ['Detected from classification'])[0]}",
                    details=f"signal_strength={signal_strength}"
                )]

                domains.add_domain(
                    name=name,
                    files=domain_files,
                    symbols=domain_symbols,
                    evidence=evidence,
                    confidence=confidence
                )
        except Exception as e:
            logger.warning(f"Domain detection failed: {e}")

        return domains

    # ===== Symbols =====

    def _build_symbol_evidence(self, repository_id: str) -> SymbolEvidence:
        """Build symbol evidence from Symbol Graph."""
        symbols = SymbolEvidence()

        # Get metrics from symbol graph
        metrics_result = build_symbol_graph(self.db, repository_id)
        metrics = metrics_result.get("metrics", {})

        symbols.total_symbols = metrics.get("symbols_total", 0)
        symbols.exported_symbols = sum(1 for t in metrics.get("symbols_by_type", {}).values() if t == "function" or t == "method")

        calls_total = metrics.get("calls_resolved", 0) + metrics.get("calls_unresolved", 0) + metrics.get("calls_ambiguous", 0)
        calls_verified = metrics.get("calls_verified", 0)
        calls_inferred = metrics.get("calls_inferred", 0)
        calls_ambiguous = metrics.get("calls_ambiguous", 0)
        calls_unresolved = metrics.get("calls_unresolved", 0)

        calls_status = EvidenceStatus.VERIFIED if calls_verified > 0 else (
            EvidenceStatus.INFERRED if calls_inferred > 0 else (
                EvidenceStatus.WEAK if calls_ambiguous > 0 else EvidenceStatus.UNKNOWN
            )
        )

        symbols.set_calls(
            value=calls_total,
            status=calls_status,
            evidence=[EvidenceRef(
                source_type="symbol_graph",
                file="symbol_graph_metrics",
                basis=f"Total CALLS edges: {calls_total} (verified={calls_verified}, inferred={calls_inferred}, ambiguous={calls_ambiguous}, unresolved={calls_unresolved})"
            )]
        )

        symbols.set_references(
            value=metrics.get("import_edges", 0),
            status=EvidenceStatus.INFERRED,
            evidence=[EvidenceRef(
                source_type="symbol_graph",
                file="symbol_graph_metrics",
                basis=f"REFERENCES edges from import statements"
            )]
        )

        symbols.set_imports(
            value=metrics.get("import_edges", 0),
            status=EvidenceStatus.INFERRED,
            evidence=[EvidenceRef(
                source_type="symbol_graph",
                file="symbol_graph_metrics",
                basis="IMPORTS edges from import statements"
            )]
        )

        symbols.set_inheritance(
            value=metrics.get("inheritance_edges", 0),
            status=EvidenceStatus.INFERRED,
            evidence=[EvidenceRef(
                source_type="symbol_graph",
                file="symbol_graph_metrics",
                basis="INHERITS edges from class inheritance"
            )]
        )

        symbols.set_implements(
            value=metrics.get("implementation_edges", 0) if "implementation_edges" in metrics else 0,
            status=EvidenceStatus.INFERRED,
            evidence=[EvidenceRef(
                source_type="symbol_graph",
                file="symbol_graph_metrics",
                basis="IMPLEMENTS edges from interface implementation"
            )]
        )

        return symbols

    # ===== Flow =====

    def _build_flow_evidence(self, repository_id: str, max_depth: int, include_inferred: bool) -> Optional[FlowEvidence]:
        """Build flow evidence from FlowTracer."""
        flow = FlowEvidence()

        try:
            # Get entry points from EntrypointService
            ep_result = self.entrypoint_service.detect_entrypoints(repository_id, limit=20)
            entry_points = ep_result.get("candidate_entrypoints", [])[:5]

            for ep in entry_points:
                ep_path = ep.get("path", "")
                if ep_path:
                    flow.entry_points.append(ep_path)

            # For each entry point, trace flow (simplified - just first few)
            for ep in entry_points[:3]:
                ep_path = ep.get("path", "")
                if ep_path:
                    # Find symbol for entry point
                    symbols = self.db.scalars(
                        select(Symbol).where(
                            Symbol.repository_id == repository_id,
                            Symbol.file_id.in_(
                                select(File.id).where(File.path == ep_path)
                            )
                        )
                    ).all()

                    if symbols:
                        entry_symbol = symbols[0]
                        # Trace flow from entry point
                        from app.schemas.flow import FlowTarget, FlowTargetType
                        flow_result = trace_flow(
                            self.db,
                            repository_id,
                            target=FlowTarget(type=FlowTargetType.SYMBOL, identifier=entry_symbol.name),
                            max_depth=min(max_depth, 5),
                            include_inferred=True
                        )

                        if flow_result.paths:
                            for path in flow_result.paths[:2]:  # Limit paths
                                flow.paths.append(FlowPath(
                                    segments=[seg.symbol for seg in path.segments],
                                    edges=[FlowEdgeEvidence(
                                        source_symbol=e.source_symbol,
                                        target_symbol=e.target_symbol,
                                        relationship=e.relationship.value if hasattr(e.relationship, "value") else str(e.relationship),
                                        status=e.status.value if hasattr(e.status, "value") else str(e.status),
                                        basis=e.basis,
                                        source_file=e.source_file,
                                        source_line=e.source_line,
                                        target_file=e.target_file,
                                        target_line=e.target_line
                                    ) for e in path.edges],
                                    distance=path.distance
                                ))
                            flow.total_symbols += path.distance
                            flow.total_edges += path.distance

                            # Add boundaries
                            for boundary in flow_result.boundaries:
                                if isinstance(boundary, dict):
                                    b_type = boundary.get("type", "unknown")
                                    b_sym_id = boundary.get("symbol_id", "")
                                    b_sym = boundary.get("symbol", "")
                                    b_reason = boundary.get("reason", "")
                                else:
                                    b_type = boundary.type.value if hasattr(boundary.type, "value") else str(boundary.type)
                                    b_sym_id = boundary.symbol_id
                                    b_sym = boundary.symbol
                                    b_reason = boundary.reason
                                flow.boundaries.append(FlowBoundary(
                                    type=b_type,
                                    symbol_id=b_sym_id,
                                    symbol=b_sym,
                                    reason=b_reason,
                                ))

            flow.total_symbols = max(flow.total_symbols, 1)
        except Exception as e:
            logger.warning(f"Flow evidence extraction failed: {e}")

        return flow if flow.paths or flow.entry_points else None

    # ===== Impact =====

    def _build_impact_evidence(self, repository_id: str, max_depth: int, include_inferred: bool) -> Optional[ImpactEvidence]:
        """Build impact evidence from ImpactAnalyzer."""
        impact = ImpactEvidence()

        try:
            # Get all symbols to analyze impact for each
            symbols = self.db.scalars(
                select(Symbol).where(Symbol.repository_id == repository_id)
                .limit(20)  # Limit for performance
            ).all()

            for symbol in symbols[:10]:  # Limit for performance
                try:
                    result = analyze_impact(
                        self.db,
                        repository_id,
                        target={"type": "symbol", "identifier": symbol.name},
                        max_depth=min(max_depth, 3),
                        include_inferred=include_inferred
                    )

                    for entity in result.get("execution_impact", []):
                        impact.execution_impact.append(ImpactCategoryItem(
                            identifier=entity["identifier"],
                            entity_type=entity["entity_type"],
                            distance=entity["distance"],
                            category=entity["category"],
                            path=entity.get("path", {}).get("segments", []),
                            relationships=[r.get("relationship_type", "") for r in entity.get("relationships", [])],
                            status=entity.get("status", "UNKNOWN")
                        ))

                    for entity in result.get("api_impact", []):
                        impact.api_impact.append(ImpactCategoryItem(
                            identifier=entity["identifier"],
                            entity_type=entity["entity_type"],
                            distance=entity["distance"],
                            category=entity["category"],
                            path=entity.get("path", {}).get("segments", []),
                            relationships=[r.get("relationship_type", "") for r in entity.get("relationships", [])],
                            status=entity.get("status", "UNKNOWN")
                        ))

                    for entity in result.get("test_impact", []):
                        impact.test_impact.append(ImpactCategoryItem(
                            identifier=entity["identifier"],
                            entity_type=entity["entity_type"],
                            distance=entity["distance"],
                            category=entity["category"],
                            path=entity.get("path", {}).get("segments", []),
                            relationships=[r.get("relationship_type", "") for r in entity.get("relationships", [])],
                            status=entity.get("status", "UNKNOWN")
                        ))

                    for entity in result.get("reference_impact", []):
                        impact.reference_impact.append(ImpactCategoryItem(
                            identifier=entity["identifier"],
                            entity_type=entity["entity_type"],
                            distance=entity["distance"],
                            category=entity["category"],
                            path=entity.get("path", {}).get("segments", []),
                            relationships=[r.get("relationship_type", "") for r in entity.get("relationships", [])],
                            status=entity.get("status", "UNKNOWN")
                        ))

                    for entity in result.get("inheritance_impact", []):
                        impact.inheritance_impact.append(ImpactCategoryItem(
                            identifier=entity["identifier"],
                            entity_type=entity["entity_type"],
                            distance=entity["distance"],
                            category=entity["category"],
                            path=entity.get("path", {}).get("segments", []),
                            relationships=[r.get("relationship_type", "") for r in entity.get("relationships", [])],
                            status=entity.get("status", "UNKNOWN")
                        ))

                    for entity in result.get("implementation_impact", []):
                        impact.implementation_impact.append(ImpactCategoryItem(
                            identifier=entity["identifier"],
                            entity_type=entity["entity_type"],
                            distance=entity["distance"],
                            category=entity["category"],
                            path=entity.get("path", {}).get("segments", []),
                            relationships=[r.get("relationship_type", "") for r in entity.get("relationships", [])],
                            status=entity.get("status", "UNKNOWN")
                        ))

                    for entity in result.get("module_impact", []):
                        impact.module_impact.append(ImpactCategoryItem(
                            identifier=entity["identifier"],
                            entity_type=entity["entity_type"],
                            distance=entity["distance"],
                            category=entity["category"],
                            path=entity.get("path", {}).get("segments", []),
                            relationships=[r.get("relationship_type", "") for r in entity.get("relationships", [])],
                            status=entity.get("status", "UNKNOWN")
                        ))

                except Exception:
                    continue  # Skip symbols that fail

        except Exception as e:
            logger.warning(f"Impact evidence extraction failed: {e}")

        # Compute blast radius
        all_impacted = (
            impact.execution_impact + impact.api_impact + impact.test_impact +
            impact.reference_impact + impact.inheritance_impact +
            impact.implementation_impact + impact.module_impact
        )

        impact.blast_radius = {
            "direct_symbols": len([i for i in impact.execution_impact if i.distance == 1]),
            "transitive_symbols": len([i for i in impact.execution_impact if i.distance > 1]),
            "affected_files": len(set(
                seg for i in all_impacted for seg in i.path if seg
            )),
            "affected_endpoints": len(impact.api_impact),
            "affected_tests": len(impact.test_impact),
            "affected_modules": 0
        }

        return impact if any([
            impact.execution_impact, impact.api_impact, impact.test_impact,
            impact.reference_impact, impact.inheritance_impact,
            impact.implementation_impact, impact.module_impact
        ]) else None

    # ===== Database =====

    def _build_database_evidence(self, repository_id: str) -> Optional[DatabaseEvidence]:
        """Build database evidence from existing detectors and configurations."""
        db_evidence = DatabaseEvidence()

        try:
            # First consume canonical active databases (never URL defaults or doc mentions!)
            from app.services.canonical_intelligence import build_canonical_intelligence
            ci = build_canonical_intelligence(self.db, repository_id)
            for db_item in ci.get("databases", []):
                db_evidence.add_database(
                    name=db_item["name"],
                    type_=db_item["type"],
                    orm=db_item.get("orm"),
                    tables=db_item.get("tables", []),
                    models=db_item.get("models", []),
                    migrations=[],
                    connection_config=[],
                    status=EvidenceStatus.VERIFIED if db_item.get("verification_status") == "STATIC_VERIFIED" else EvidenceStatus.INFERRED,
                    evidence=[
                        EvidenceRef(
                            source_type="import",
                            file=ev.get("file"),
                            line=ev.get("line"),
                            basis=f"Active database usage in {ev.get('file')}:{ev.get('line', 1)}",
                            details=(ev.get("excerpt") or "")[:140],
                        )
                        for ev in (db_item.get("evidence") or [])[:3]
                    ],
                )
            if db_evidence.databases:
                return db_evidence

            # Check ONLY non-test, non-example, non-doc production manifests & imports
            import re as _re
            _NON_PROD = {
                "test", "tests", "__tests__", "spec", "specs", "example", "examples",
                "doc", "docs", "docs_src", "fixture", "fixtures", "testdata", "bench", "benchmarks", "demo", "demos",
            }
            config_files = self.db.execute(
                select(File.path, File.content, File.file_kind, File.is_test).where(
                    File.repository_id == repository_id,
                    File.file_kind.in_(["build", "config", "source"]),
                    File.is_test.is_(False),
                    File.is_vendor.is_(False),
                    File.is_generated.is_(False),
                    File.content.isnot(None),
                ).limit(400)
            ).all()

            db_types_found = set()
            orms_found = set()
            tables_found = set()
            models_found = set()
            migrations_found = set()
            evidence_refs = {}

            _DB_IMPORT_PATTERNS = {
                "PostgreSQL": _re.compile(r"(?:^|\n)\s*(?:import|from)\s+(?:psycopg|psycopg2|asyncpg|pg)\b|\"pg\"|'pg'|\"psycopg|\"github\.com/lib/pq\"|\"github\.com/jackc/pgx", _re.MULTILINE),
                "MySQL": _re.compile(r"(?:^|\n)\s*(?:import|from)\s+(?:pymysql|mysqlclient|MySQLdb|mysql2)\b|\"mysql2?\"|'mysql2?'|\"github\.com/go-sql-driver/mysql\"", _re.MULTILINE),
                "SQLite": _re.compile(r"(?:^|\n)\s*(?:import|from)\s+(?:sqlite3|aiosqlite|better-sqlite3)\b|\"better-sqlite3\"|'better-sqlite3'", _re.MULTILINE),
                "MongoDB": _re.compile(r"(?:^|\n)\s*(?:import|from)\s+(?:pymongo|motor|mongoose|mongodb)\b|\"(?:mongoose|mongodb)\"|'(?:mongoose|mongodb)'", _re.MULTILINE),
                "Redis": _re.compile(r"(?:^|\n)\s*(?:import|from)\s+(?:redis|aioredis|ioredis)\b|\"(?:redis|ioredis)\"|'(?:redis|ioredis)'|\"github\.com/redis/go-redis", _re.MULTILINE),
            }
            _ORM_IMPORT_PATTERNS = {
                "SQLAlchemy": _re.compile(r"(?:^|\n)\s*(?:import|from)\s+sqlalchemy\b", _re.MULTILINE),
                "Prisma": _re.compile(r"(?:^|\n)\s*(?:import|from)\s+.*@prisma/client|datasource\s+db\s*\{", _re.MULTILINE),
                "Mongoose": _re.compile(r"(?:^|\n)\s*(?:import|from|const\s+\w+\s*=\s*require\()\s*['\"]mongoose['\"]", _re.MULTILINE),
                "TypeORM": _re.compile(r"(?:^|\n)\s*(?:import|from)\s+.*['\"]typeorm['\"]", _re.MULTILINE),
                "Drizzle": _re.compile(r"(?:^|\n)\s*(?:import|from)\s+.*['\"]drizzle-orm", _re.MULTILINE),
            }

            for path, content, fkind, is_test in config_files:
                if not content or is_test:
                    continue
                parts = {p.lower() for p in (path or "").replace("\\", "/").split("/")[:-1]}
                if parts & _NON_PROD:
                    continue
                # Skip migration/manifest prose files unless code imports or alembic/prisma schema
                if fkind == "source":
                    for db_name, pat in _DB_IMPORT_PATTERNS.items():
                        if pat.search(content):
                            db_types_found.add(db_name)
                            evidence_refs.setdefault(db_name, path)
                    for orm_name, pat in _ORM_IMPORT_PATTERNS.items():
                        if pat.search(content):
                            orms_found.add(orm_name)
                            if orm_name == "SQLAlchemy":
                                table_matches = _re.findall(r'__tablename__\s*=\s*["\']([^"\']+)["\']', content)
                                tables_found.update(table_matches)
                                if table_matches:
                                    model_matches = _re.findall(r'class\s+([A-Z][a-zA-Z0-9_]*)\s*\(', content)
                                    models_found.update(model_matches)
                if "migrations/" in (path or "").lower() or "alembic/versions/" in (path or "").lower():
                    migrations_found.add(path)

            for db_type in sorted(db_types_found):
                ev_file = evidence_refs.get(db_type, "production_imports")
                db_evidence.add_database(
                    name=db_type,
                    type_=db_type,
                    orm=", ".join(sorted(orms_found)) if orms_found else None,
                    tables=sorted(tables_found),
                    models=sorted(models_found),
                    migrations=sorted(migrations_found),
                    connection_config=[],
                    status=EvidenceStatus.VERIFIED if orms_found else EvidenceStatus.INFERRED,
                    evidence=[EvidenceRef(
                        source_type="import",
                        file=ev_file,
                        basis=f"Direct production import detected in {ev_file}"
                    )]
                )

        except Exception as e:
            logger.warning(f"Database evidence extraction failed: {e}")

        return db_evidence if db_evidence.databases else None

    # ===== Dependencies =====

    def _build_dependency_evidence(self, repository_id: str) -> Optional[DependencyEvidence]:
        """Build dependency evidence from manifests and imports."""
        deps = DependencyEvidence()

        try:
            # Manifest files
            manifest_files = self.db.execute(
                select(File.path, File.content).where(
                    File.repository_id == repository_id,
                    File.path.in_(["package.json", "requirements.txt", "pyproject.toml", "pom.xml", "build.gradle", "Cargo.toml", "go.mod"]),
                    File.content.isnot(None),
                )
            ).all()

            for path, content in manifest_files:
                if not content:
                    continue
                if path.endswith("package.json"):
                    import json
                    try:
                        data = json.loads(content)
                        for dep_type in ["dependencies", "devDependencies", "peerDependencies"]:
                            for pkg, version in data.get(dep_type, {}).items():
                                deps.add_declared(pkg, version, "npm", [
                                    EvidenceRef(source_type="manifest", file=path, basis=f"Declared in {dep_type} of package.json")
                                ])
                    except Exception:
                        pass
                elif path.endswith("requirements.txt") or path.endswith("pyproject.toml"):
                    for line in content.splitlines():
                        line = line.strip()
                        if line and not line.startswith("#"):
                            pkg = line.split("==")[0].split(">=")[0].split("<=")[0].strip()
                            if pkg:
                                deps.add_declared(pkg, None, "pypi", [
                                    EvidenceRef(source_type="manifest", file=path, basis="Declared in requirements")
                                ])
                elif path.endswith("pom.xml"):
                    # Simple XML parsing for Maven
                    import re
                    deps_xml = re.findall(r'<artifactId>([^<]+)</artifactId>\s*<version>([^<]+)</version>', content)
                    for artifact, version in deps_xml:
                        deps.add_declared(artifact, version, "maven", [
                            EvidenceRef(source_type="manifest", file=path, basis="Maven dependency")
                        ])
                elif path.endswith("Cargo.toml"):
                    for line in content.splitlines():
                        if "=" in line and not line.strip().startswith("#"):
                            pkg = line.split("=")[0].strip()
                            if pkg:
                                deps.add_declared(pkg, None, "cargo", [
                                    EvidenceRef(source_type="manifest", file=path, basis="Cargo dependency")
                                ])

            # Imported dependencies from symbol graph edges
            import_edges = self.db.execute(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == repository_id,
                    SymbolEdge.edge_type.in_(["import", "from_import", "require", "AST_IMPORT"]),
                    SymbolEdge.verified == True,
                ).limit(100)
            ).scalars().all()

            for edge in import_edges:
                source = self.db.get(Symbol, edge.source_symbol_id)
                target = self.db.get(Symbol, edge.target_symbol_id)
                if source and target:
                    deps.add_imported(
                        target.name,
                        None,
                        "pypi" if "import" in edge.edge_type.lower() else "npm",
                        [EvidenceRef(
                            source_type="symbol_graph",
                            file="symbol_edges",
                            basis=f"Import edge from {source.name} to {target.name}"
                        )]
                    )

            # Execution evidence from CALLS edges to external libraries
            calls_edges = self.db.execute(
                select(SymbolEdge).where(
                    SymbolEdge.repository_id == repository_id,
                    SymbolEdge.edge_type == "CALLS",
                    SymbolEdge.verified == True,
                ).limit(50)
            ).scalars().all()

            external_libs = set()
            for edge in calls_edges:
                target = self.db.get(Symbol, edge.target_symbol_id)
                if target and target.qualified_name:
                    # Check if it's an external library
                    ext_prefixes = ("fastapi.", "flask.", "django.", "sqlalchemy.", "pydantic.", "celery.", "redis.",
                                    "requests.", "httpx.", "boto3.", "numpy.", "pandas.", "torch.", "tensorflow.",
                                    "react.", "vue.", "angular.", "express.", "lodash.", "axios.", "moment.",
                                    "java.", "javax.", "org.springframework.", "com.fasterxml.")
                    if any(target.qualified_name.startswith(p) for p in ext_prefixes):
                        external_libs.add(target.qualified_name.split(".")[0])

            for lib in external_libs:
                deps.add_execution(
                    lib, None, "pypi" if "." in lib else "maven",
                    [EvidenceRef(
                        source_type="symbol_graph",
                        file="symbol_edges",
                        basis=f"CALLS edge to external library {lib}"
                    )]
                )

        except Exception as e:
            logger.warning(f"Dependency evidence extraction failed: {e}")

        return deps if deps.declared or deps.imported or deps.execution else None

    # ===== Configuration =====

    def _build_configuration_evidence(self, repository_id: str) -> Optional[ConfigurationEvidence]:
        """Build configuration evidence from config files and environment."""
        config = ConfigurationEvidence()

        try:
            # Find config files
            config_files = self.db.execute(
                select(File.path, File.content).where(
                    File.repository_id == repository_id,
                    File.file_kind.in_(["config", "source"]),
                    File.content.isnot(None),
                ).limit(50)
            ).all()

            for path, content in config_files:
                if not content:
                    continue
                path_lower = path.lower()

                # .env files
                if path_lower.endswith(".env") or path_lower.endswith(".env.example") or path_lower.endswith(".env.local"):
                    for line in content.splitlines():
                        line = line.strip()
                        if line and "=" in line and not line.startswith("#"):
                            var_name = line.split("=")[0].strip()
                            if var_name:
                                config.add_env_var(var_name, path, EvidenceStatus.VERIFIED, [
                                    EvidenceRef(source_type="config_file", file=path, basis=f"Environment variable in {path}")
                                ])

                # Config files (yaml, yml, toml, ini, json)
                elif path_lower.endswith((".yaml", ".yml", ".toml", ".ini", ".json", ".conf", ".config")):
                    config.add_config_file(path, "config_file", EvidenceStatus.VERIFIED, [
                        EvidenceRef(source_type="config_file", file=path, basis="Configuration file")
                    ])

                # Docker files
                elif "dockerfile" in path_lower or path_lower.endswith("docker-compose.yml") or path_lower.endswith("docker-compose.yaml"):
                    config.add_docker(path, "docker", EvidenceStatus.VERIFIED, [
                        EvidenceRef(source_type="docker_file", file=path, basis="Docker configuration")
                    ])

                # Kubernetes manifests
                elif path_lower.endswith((".yaml", ".yml")) and ("k8s" in path_lower or "kubernetes" in path_lower or "deployment" in content.lower() or "service" in content.lower()):
                    config.add_k8s(path, "k8s_manifest", EvidenceStatus.INFERRED, [
                        EvidenceRef(source_type="config_file", file=path, basis="Kubernetes manifest")
                    ])

            # Detect ports from config
            for path, content in config_files:
                if content:
                    import re
                    port_matches = re.findall(r'(?:port|PORT)\s*[=:]\s*(\d{2,5})', content)
                    for port in port_matches:
                        config.add_port(port, path, EvidenceStatus.INFERRED, [
                            EvidenceRef(source_type="config_file", file=path, basis=f"Port {port} detected in config")
                        ])

        except Exception as e:
            logger.warning(f"Configuration evidence extraction failed: {e}")

        return config if any([config.env_vars, config.config_files, config.docker_config, config.k8s_manifests, config.service_urls, config.ports]) else None

    # ===== README Claims =====

    def _extract_readme_claims(self, repository_id: str) -> List[READMEClaim]:
        """Extract claims from README files."""
        claims = []

        try:
            readme_files = self.db.execute(
                select(File.path, File.content).where(
                    File.repository_id == repository_id,
                    File.path.ilike("%readme%"),
                    File.content.isnot(None),
                )
            ).all()

            for path, content in readme_files:
                if not content:
                    continue

                # Extract technology claims
                import re
                # Look for technology mentions
                tech_keywords = ["postgresql", "postgres", "mysql", "sqlite", "mongodb", "redis", "redis",
                                 "fastapi", "flask", "django", "express", "spring", "django",
                                 "react", "vue", "angular", "svelte", "next", "nuxt",
                                 "docker", "kubernetes", "k8s", "terraform", "ansible",
                                 "jwt", "oauth", "oauth2", "auth", "authentication",
                                 "graphql", "rest", "grpc", "websocket", "ws"]

                content_lower = content.lower()
                for tech in tech_keywords:
                    if tech in content_lower:
                        # Find context around the mention
                        idx = content_lower.find(tech)
                        context_start = max(0, idx - 100)
                        context_end = min(len(content), idx + 100)
                        context = content[context_start:context_end].strip()

                        claims.append(READMEClaim(
                            claim=f"Uses {tech}",
                            status=EvidenceStatus.INFERRED,
                            evidence=[EvidenceRef(
                                source_type="readme",
                                file="README",
                                basis=f"README mentions {tech}",
                                details=context[:200]
                            )],
                            implementation_evidence=[]
                        ))

        except Exception as e:
            logger.warning(f"README claim extraction failed: {e}")

        return claims

    def _compare_readme_vs_implementation(self, repository_id: str, readme_claims: List[READMEClaim]) -> List[str]:
        """Compare README claims against implementation evidence."""
        notes = []

        try:
            # Get technology evidence
            tech_evidence = self._build_technology_evidence(repository_id)
            api_evidence = self._build_api_evidence(repository_id)
            db_evidence = self._build_database_evidence(repository_id)

            tech_names = set()
            for item in tech_evidence.languages + tech_evidence.frameworks + tech_evidence.databases + tech_evidence.orms:
                tech_names.add(item.name.lower())

            api_names = set()
            if api_evidence:
                for ep in api_evidence.endpoints:
                    api_names.add(ep.path.lower())

            db_names = set()
            if db_evidence:
                for db in db_evidence.databases:
                    db_names.add(db.name.lower())

            for claim in readme_claims:
                # Check if claim matches implementation
                claim_lower = claim.claim.lower()
                matched = False

                for tech in tech_names:
                    if tech in claim_lower:
                        matched = True
                        break

                for api in api_names:
                    if api in claim_lower:
                        matched = True
                        break

                for db in db_names:
                    if db in claim_lower:
                        matched = True
                        break

                if not matched:
                    notes.append(f"README CLAIM (no implementation evidence): {claim.claim}")
                else:
                    claim.status = EvidenceStatus.VERIFIED

        except Exception as e:
            logger.warning(f"README vs implementation comparison failed: {e}")

        return notes