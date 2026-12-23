"""
BlueprintService v5 — Evidence-Backed Blueprint Generation (Priority 5 Phase 3)

CONSUMES RepositoryBrain as single source of truth.
LLM only explains validated facts — never generates factual repository intelligence.

Key changes from v4:
- REMOVED: All independent repository analysis (tech detection, architecture, domains, etc.)
- ADDED: RepositoryBrain consumption via RepositoryBrainService
- MAPPING: RepositoryBrain evidence -> Blueprint presentation schema
- LLM: Only narrative enhancement (descriptions, rebuild summaries)
- VALIDATION: BlueprintValidator ensures evidence-backed standards
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.db.models.repository import Repository
from app.llm.providers import get_chat_provider
from app.schemas.blueprint import (
    BlueprintFullResponse,
    BlueprintRepositoryOverview,
    BlueprintTechnologyStack,
    BlueprintTechnologyItem,
    BlueprintArchitectureAnalysis,
    BlueprintDomainItem,
    BlueprintServiceItem,
    BlueprintAPIEndpoint,
    BlueprintDatabaseArchitecture,
    BlueprintWorkflowItem,
    BlueprintSecurityItem,
    BlueprintEnvironmentVariable,
    BlueprintConfidenceReport,
    BlueprintEvidenceReport,
    BlueprintRepositoryRisk,
    BlueprintGapItem,
    BlueprintRebuildPrompts,
    BlueprintProjectOverview,
    BlueprintMajorModule,
    BlueprintSystemComponents,
    BlueprintOnboardingGuide,
    BlueprintBuildPlanStep,
    BlueprintDataModel,
    BlueprintDependencyGraph,
    BlueprintArchitectureDiagrams,
    BlueprintDatabaseSchema,
    BlueprintMetadata,
    EvidenceStatus,
    EvidenceSourceType,
    EvidenceRef,
    ProvenancedValue,
)
from app.schemas.repository_brain import (
    RepositoryBrain,
    TechnologyEvidence,
    APIEvidence,
    ArchitectureEvidence,
    DomainEvidence,
    SystemTypeEvidence,
    DatabaseEvidence,
    DependencyEvidence,
    ConfigurationEvidence,
    FlowEvidence,
    ImpactEvidence,
    SymbolEvidence,
    READMEClaim,
)
from app.services.repository_brain_service import RepositoryBrainService, BuildBrainRequest
from app.services.blueprint_validator import BlueprintValidator, BlueprintValidationConfig


logger = logging.getLogger(__name__)


class BlueprintService:
    """
    Blueprint generation service — PRESENTATION LAYER only.

    Consumes RepositoryBrain (deterministic, evidence-backed facts)
    and maps to Blueprint schema with full provenance preservation.

    The LLM is ONLY used for:
    - Natural language descriptions
    - Rebuild summaries
    - Risk/gap narrative
    - Onboarding notes

    NEVER for: tech detection, architecture classification, domain identification,
    API enumeration, database schema, service discovery, or any factual claims.
    """

    def __init__(self, db: Session):
        self.db = db
        self.brain_service = RepositoryBrainService(db)
        self.validator = BlueprintValidator(BlueprintValidationConfig())
        self._llm_provider = None

    def _get_llm_provider(self):
        """Lazy-load LLM provider."""
        if self._llm_provider is None:
            self._llm_provider = get_chat_provider()
        return self._llm_provider

    def generate(
        self,
        repository: Repository,
        selected_entrypoint: Optional[str] = None,
        generation_mode: str = "evidence_backed",
        include_llm_enhancement: bool = True,
    ) -> Dict[str, Any]:
        """
        Generate blueprint from RepositoryBrain.

        Args:
            repository: Repository model
            selected_entrypoint: Optional specific entrypoint to focus on
            generation_mode: "evidence_backed" (default) or "legacy"
            include_llm_enhancement: Whether to add LLM narrative enhancement

        Returns:
            Dictionary matching BlueprintFullResponse schema
        """
        logger.info(f"Generating evidence-backed blueprint for repo {repository.id}")

        # 1. Build RepositoryBrain (deterministic, evidence-backed)
        brain_request = BuildBrainRequest(
            repository_id=repository.id,
            include_flows=True,
            include_impact=True,
            include_database=True,
            include_dependencies=True,
            include_configuration=True,
            include_readme_claims=True,
            max_depth=10,
            include_inferred=False,  # Only VERIFIED/INFERRED
        )
        brain_response = self.brain_service.build_brain(brain_request)
        brain: RepositoryBrain = brain_response.brain

        if brain_response.warnings:
            logger.warning(f"RepositoryBrain warnings: {brain_response.warnings}")

        # 2. Map RepositoryBrain -> Blueprint (presentation layer)
        blueprint = self._map_brain_to_blueprint(
            repository, brain, selected_entrypoint, include_llm_enhancement
        )

        # 3. Validate blueprint meets evidence standards
        validation_result = self.validator.validate(blueprint)
        if not validation_result.is_valid:
            logger.warning(f"Blueprint validation issues: {validation_result.issues}")

        # 4. Keep confidence consistent across header chip and confidence report card
        #    (validation_result.overall_score is recorded separately in critic_notes)
        blueprint.metadata.overall_confidence = blueprint.confidence_report.overall
        if validation_result.issues:
            blueprint.evidence_report.critic_notes.append(
                f"VALIDATION_SCORE: {validation_result.overall_score}% ({len(validation_result.issues)} issue(s))"
            )
        blueprint.evidence_report.critic_notes.extend(
            [f"VALIDATION: {i.message}" for i in validation_result.issues if i.severity == "error"]
        )

        # 5. Sanitize for JSON safety
        return self._sanitize_for_json(blueprint.model_dump())

    def _map_brain_to_blueprint(
        self,
        repository: Repository,
        brain: RepositoryBrain,
        selected_entrypoint: Optional[str],
        include_llm_enhancement: bool,
    ) -> BlueprintFullResponse:
        """Map RepositoryBrain evidence to Blueprint presentation schema."""

        # --- LLM Enhancement (only for narrative) ---
        llm_data = {}
        if include_llm_enhancement:
            llm_data = self._enhance_with_llm(repository, brain)

        # --- Map each section ---
        repo_overview = self._map_repository_overview(repository, brain, llm_data)
        arch_analysis = self._map_architecture(brain, llm_data)
        tech_stack = self._map_technology_stack(brain)
        domains = self._map_domains(brain)
        services = self._map_services(brain)
        apis = self._map_apis(brain)
        database = self._map_database(brain)
        workflows = self._map_workflows(brain, selected_entrypoint)
        security = self._map_security(brain)
        env_vars = self._map_environment_variables(brain)

        # --- Reports ---
        confidence_report = self._map_confidence_report(brain)
        evidence_report = self._map_evidence_report(brain)

        # --- Risks & Gaps ---
        risks = self._map_risks(brain)
        gaps = self._map_gaps(brain, repository)

        # --- Backward-compat sections ---
        project_overview = self._map_project_overview(repo_overview, arch_analysis)
        major_modules = self._map_major_modules(domains)
        system_components = self._map_system_components(services, apis, database)
        onboarding = self._map_onboarding(brain, llm_data)
        build_plan = self._map_build_plan(tech_stack, arch_analysis, domains, services, apis)
        data_models = self._map_data_models(brain)
        dep_graph = self._map_dependency_graph(brain)
        arch_diagrams = self._map_architecture_diagrams(brain)
        rebuild_prompts = self._map_rebuild_prompts(repo_overview, arch_analysis, tech_stack, domains, services, apis, database, env_vars, llm_data)
        db_schema = self._map_database_schema(database)

        # --- Metadata ---
        metadata = self._map_metadata(brain, confidence_report, evidence_report, risks, gaps, domains, services, apis, data_models, env_vars, database)

        return BlueprintFullResponse(
            repo_id=repository.id,
            generated_at=datetime.now(timezone.utc),
            generation_mode="evidence_backed",
            llm_model=llm_data.get("model"),
            llm_status=llm_data.get("status"),

            # v3 sections
            repository_overview=repo_overview,
            architecture_analysis=arch_analysis,
            technology_stack=tech_stack,
            business_domains=domains,
            service_architecture=services,
            api_architecture=apis,
            database_architecture=database,
            core_workflows=workflows,
            security_considerations=security,
            environment_variables=env_vars,
            confidence_report=confidence_report,
            evidence_report=evidence_report,

            # v2 backward-compat
            project_overview=project_overview,
            architecture_overview=arch_analysis,
            major_modules=major_modules,
            system_components=system_components,
            onboarding_guide=onboarding,
            build_plan=build_plan,
            api_specification=apis,
            data_models=data_models,
            configuration_map=env_vars,
            dependency_graph=dep_graph,
            function_call_graph=[],
            database_schema=db_schema,
            frontend_backend_map=[],
            architecture_diagrams=arch_diagrams,
            rebuild_prompts=rebuild_prompts,
            repository_risks=risks,
            gap_analysis=gaps,
            coding_prompt=rebuild_prompts.base_prompt,
            metadata=metadata,
        )

    # =========================================================================
    # MAPPING METHODS - RepositoryBrain -> Blueprint
    # =========================================================================

    def _map_repository_overview(
        self, repository: Repository, brain: RepositoryBrain, llm_data: Dict
    ) -> BlueprintRepositoryOverview:
        """Map identity + system_type to repository overview."""
        identity = brain.identity
        system_type = brain.system_type

        # Build evidence refs from system_type evidence
        type_evidence = []
        if system_type and system_type.evidence:
            type_evidence = [
                EvidenceRef(
                    source_type=EvidenceSourceType(e.source_type),
                    file=e.file,
                    line=e.line,
                    line_end=e.line_end,
                    symbol=e.symbol,
                    basis=e.basis,
                    details=e.details,
                )
                for e in system_type.evidence
            ]

        return BlueprintRepositoryOverview(
            type=system_type.type if system_type else "UNKNOWN",
            type_confidence=system_type.confidence if system_type else 0,
            type_evidence=type_evidence,
            description=llm_data.get("repository_description", system_type.evidence[0].basis if system_type and system_type.evidence else ""),
            repository_url=repository.repo_url,
        )

    def _map_architecture(
        self, brain: RepositoryBrain, llm_data: Dict
    ) -> BlueprintArchitectureAnalysis:
        """Map architecture evidence to blueprint."""
        arch = brain.architecture
        if not arch:
            return BlueprintArchitectureAnalysis()

        evidence_refs = [
            EvidenceRef(
                source_type=EvidenceSourceType(e.source_type),
                file=e.file,
                line=e.line,
                line_end=e.line_end,
                symbol=e.symbol,
                basis=e.basis,
                details=e.details,
            )
            for e in arch.evidence
        ]

        return BlueprintArchitectureAnalysis(
            primary_pattern=arch.pattern,
            description=llm_data.get("architecture_description", ""),
            confidence=arch.confidence,
            evidence=evidence_refs,
            supporting_files=arch.supporting_files,
            supporting_directories=arch.supporting_directories,
        )

    def _map_technology_stack(self, brain: RepositoryBrain) -> BlueprintTechnologyStack:
        """Map technology evidence to blueprint tech stack."""
        tech = brain.technology
        if not tech:
            return BlueprintTechnologyStack()

        def map_items(items: List) -> List[BlueprintTechnologyItem]:
            return [
                BlueprintTechnologyItem(
                    name=item.name,
                    category=item.category,
                    status=item.status,
                    evidence=[
                        EvidenceRef(
                            source_type=EvidenceSourceType(e.source_type),
                            file=e.file,
                            line=e.line,
                            line_end=e.line_end,
                            symbol=e.symbol,
                            basis=e.basis,
                            details=e.details,
                        )
                        for e in item.evidence
                    ],
                    version=item.version,
                    framework_category=getattr(item, 'framework_category', None),
                    evidence_tier=getattr(item, 'evidence_tier', None),
                )
                for item in items
            ]

        stack = BlueprintTechnologyStack(
            languages=map_items(tech.languages),
            frameworks=map_items(tech.frameworks),
            databases=map_items(tech.databases),
            infrastructure=map_items(tech.infrastructure),
            ai_ml=map_items(tech.ai_ml),
            queues=map_items(tech.queues),
            orms=map_items(tech.orms),
            testing_frameworks=map_items(tech.testing_frameworks),
        )

        # Backward-compat flat lists
        stack.backend = [item.name for item in stack.frameworks if getattr(item, 'framework_category', None) == "application_framework"]
        stack.database = [item.name for item in stack.databases]
        stack.frontend = [item.name for item in stack.frameworks if "frontend" in item.category.lower() or "react" in item.name.lower() or "vue" in item.name.lower() or "angular" in item.name.lower()]
        stack.ai = [item.name for item in stack.ai_ml]

        return stack

    def _map_domains(self, brain: RepositoryBrain) -> List[BlueprintDomainItem]:
        """Map domain evidence to blueprint domains."""
        domain_evidence = brain.domains
        if not domain_evidence:
            return []

        result = []
        for d in domain_evidence.domains:
            evidence_refs = [
                EvidenceRef(
                    source_type=EvidenceSourceType(e.source_type),
                    file=e.file,
                    line=e.line,
                    line_end=e.line_end,
                    symbol=e.symbol,
                    basis=e.basis,
                    details=e.details,
                )
                for e in d.evidence
            ]

            result.append(BlueprintDomainItem(
                name=d.name,
                description="",  # Filled by LLM if available
                files=d.files,
                symbols=d.symbols,
                api_routes=[],  # Not directly in DomainItem, could be derived
                services=[],    # Not directly in DomainItem
                tables=[],      # Not directly in DomainItem
                entry_files=d.files[:3] if d.files else [],
                confidence=d.confidence,
                evidence=evidence_refs,
            ))

        return result

    def _map_services(self, brain: RepositoryBrain) -> List[BlueprintServiceItem]:
        """Map services from domains + impact analysis."""
        # Services are derived from domains and impact analysis
        services = []

        # From domains - services listed there
        if brain.domains:
            for domain in brain.domains.domains:
                for svc_name in domain.symbols:
                    if any(kw in svc_name.lower() for kw in ["service", "handler", "manager", "controller", "worker"]):
                        services.append(BlueprintServiceItem(
                            name=svc_name,
                            purpose=f"Service in {domain.name} domain",
                            file=domain.files[0] if domain.files else None,
                            domain=domain.name,
                            confidence=domain.confidence,
                            evidence=[
                                EvidenceRef(
                                    source_type=EvidenceSourceType(e.source_type),
                                    file=e.file,
                                    line=e.line,
                                    line_end=e.line_end,
                                    symbol=e.symbol,
                                    basis=e.basis,
                                    details=e.details,
                                )
                                for e in domain.evidence
                            ],
                        ))

        # From impact analysis - high-impact symbols
        if brain.impact:
            for impact_item in brain.impact.execution_impact[:5]:
                if impact_item.entity_type == "symbol" and not any(s.name == impact_item.identifier for s in services):
                    services.append(BlueprintServiceItem(
                        name=impact_item.identifier,
                        purpose=f"High-impact component (blast radius: {impact_item.distance} hops)",
                        file=impact_item.path[0] if impact_item.path else None,
                        domain="core",
                        confidence=80 if impact_item.status == "STATIC_VERIFIED" else 50,
                        evidence=[
                            EvidenceRef(
                                source_type=EvidenceSourceType.IMPACT_ANALYSIS,
                                file=impact_item.path[0] if impact_item.path else None,
                                basis=f"impact analysis: {impact_item.category}",
                            )
                        ],
                    ))

        return services[:10]

    def _map_apis(self, brain: RepositoryBrain) -> List[BlueprintAPIEndpoint]:
        """Map API evidence to blueprint endpoints, excluding examples/docs/tests."""
        api_evidence = brain.apis
        if not api_evidence:
            return []

        _EXCLUDED_SEGMENTS = {
            "example", "examples", "doc", "docs", "docs_src",
            "test", "tests", "__tests__", "fixture", "fixtures", "testdata",
            "data", "logs", "log", "benchmarks", "benchmark",
        }

        result = []
        for ep in api_evidence.endpoints:
            handler_file = ep.handler_file or ""
            parts = {p.lower() for p in handler_file.replace("\\", "/").split("/")[:-1]}
            if parts & _EXCLUDED_SEGMENTS:
                continue

            evidence_refs = [
                EvidenceRef(
                    source_type=EvidenceSourceType(e.source_type),
                    file=e.file,
                    line=e.line,
                    line_end=e.line_end,
                    symbol=e.symbol,
                    basis=e.basis,
                    details=e.details,
                )
                for e in ep.evidence
            ]

            result.append(BlueprintAPIEndpoint(
                method=ep.method,
                path=ep.path,
                handler=ep.handler_symbol,
                handler_file=ep.handler_file,
                handler_line=ep.handler_line,
                framework=ep.framework,
                status=ep.status,
                evidence=evidence_refs,
            ))

        return result

    def _map_database(self, brain: RepositoryBrain) -> BlueprintDatabaseArchitecture:
        """Map database evidence to blueprint."""
        db_evidence = brain.database
        if not db_evidence:
            return BlueprintDatabaseArchitecture()

        # Use first database as primary
        primary_db = db_evidence.databases[0] if db_evidence.databases else None

        evidence_refs = []
        if primary_db:
            evidence_refs = [
                EvidenceRef(
                    source_type=EvidenceSourceType(e.source_type),
                    file=e.file,
                    line=e.line,
                    line_end=e.line_end,
                    symbol=e.symbol,
                    basis=e.basis,
                    details=e.details,
                )
                for e in primary_db.evidence
            ]

        return BlueprintDatabaseArchitecture(
            db_type=primary_db.name if primary_db else None,
            db_paradigm=(
                ("Relational" if (primary_db.type or "").lower() in ("postgresql", "mysql", "sqlite", "mariadb", "oracle", "mssql") else "Document")
                if primary_db else None
            ),
            orm=primary_db.orm if primary_db else (db_evidence.orms[0] if db_evidence.orms else None),
            tables=[{"name": t} for t in (primary_db.tables if primary_db else [])],
            collections=[{"name": c} for c in (primary_db.models if primary_db else [])],
            relationships=[],
            entity_diagram="",
            total_tables=len(primary_db.tables) if primary_db else 0,
            evidence=evidence_refs,
        )

    def _map_workflows(
        self, brain: RepositoryBrain, selected_entrypoint: Optional[str]
    ) -> List[BlueprintWorkflowItem]:
        """Map flow evidence to workflows."""
        flows = brain.flows
        if not flows:
            return []

        result = []
        # Use entry points as workflow starts
        for i, entry in enumerate(flows.entry_points[:5]):
            # Find paths starting from this entry
            entry_paths = [p for p in flows.paths if p.segments and p.segments[0] == entry]
            if not entry_paths:
                continue

            path = entry_paths[0]
            evidence_refs = []
            for edge in path.edges[:5]:
                evidence_refs.append(EvidenceRef(
                    source_type=EvidenceSourceType.FLOW_TRACE,
                    file=edge.source_file,
                    line=edge.source_line,
                    line_end=edge.target_line,
                    symbol=f"{edge.source_symbol} -> {edge.target_symbol}",
                    basis=edge.basis or f"{edge.relationship} ({edge.status})",
                ))

            result.append(BlueprintWorkflowItem(
                name=f"Workflow: {entry}",
                description=f"Execution path from {entry} ({path.distance} hops)",
                entry_point=entry,
                steps=path.segments,
                services=[],  # Could be derived from segments
                confidence=80 if all(e.status == "STATIC_VERIFIED" for e in path.edges[:3]) else 50,
                evidence=evidence_refs,
            ))

        return result

    def _map_security(self, brain: RepositoryBrain) -> List[BlueprintSecurityItem]:
        """Map security from dependencies + configuration."""
        security = []

        # From dependencies - known vulnerable patterns
        if brain.dependencies:
            for dep in brain.dependencies.declared + brain.dependencies.imported:
                if any(vuln in dep.package.lower() for vuln in ["log4j", "spring-core", "jackson"]):
                    security.append(BlueprintSecurityItem(
                        category="vulnerable_dependency",
                        description=f"Potentially vulnerable dependency: {dep.package}",
                        severity="high",
                        evidence=[
                            EvidenceRef(
                                source_type=EvidenceSourceType.DEPENDENCY_EVIDENCE,
                                file=dep.evidence[0].file if dep.evidence else None,
                                basis=f"Declared dependency: {dep.package}@{dep.version}",
                            )
                        ],
                        location=dep.evidence[0].file if dep.evidence else None,
                    ))

        # From configuration - exposed secrets
        if brain.configuration:
            for env in brain.configuration.env_vars:
                if any(secret in env.name.lower() for secret in ["secret", "key", "token", "password", "api_key"]):
                    if env.source and ".env.example" not in env.source:
                        security.append(BlueprintSecurityItem(
                            category="exposed_secret",
                            description=f"Potential secret in config: {env.name}",
                            severity="medium",
                            evidence=[
                                EvidenceRef(
                                    source_type=EvidenceSourceType.CONFIG,
                                    file=env.source,
                                    basis=f"Environment variable {env.name} in {env.source}",
                                )
                            ],
                            location=env.source,
                        ))

        return security[:10]

    def _map_environment_variables(self, brain: RepositoryBrain) -> List[BlueprintEnvironmentVariable]:
        """Map configuration evidence to env vars."""
        config = brain.configuration
        if not config:
            return []

        result = []
        for env in config.env_vars[:20]:
            evidence_refs = [
                EvidenceRef(
                    source_type=EvidenceSourceType(e.source_type),
                    file=e.file,
                    line=e.line,
                    line_end=e.line_end,
                    symbol=e.symbol,
                    basis=e.basis,
                    details=e.details,
                )
                for e in env.evidence
            ]

            result.append(BlueprintEnvironmentVariable(
                name=env.name,
                category=self._categorize_env_var(env.name),
                source=env.source,
                required=True,
                status=env.status,
                evidence=evidence_refs,
            ))

        return result

    def _categorize_env_var(self, name: str) -> str:
        """Categorize environment variable."""
        name_lower = name.lower()
        if any(k in name_lower for k in ["db", "database", "postgres", "mysql", "mongo", "redis"]):
            return "database"
        if any(k in name_lower for k in ["api", "key", "token", "secret", "auth", "jwt"]):
            return "auth"
        if any(k in name_lower for k in ["llm", "openai", "anthropic", "gemini", "model"]):
            return "llm"
        if any(k in name_lower for k in ["port", "host", "url", "endpoint"]):
            return "network"
        return "config"

    def _map_confidence_report(self, brain: RepositoryBrain) -> BlueprintConfidenceReport:
        """Build confidence report strictly from brain evidence quality (0% when no evidence exists)."""
        def calc_confidence(items_with_evidence: List) -> int:
            """Ratio of evidence-backed items (STATIC_VERIFIED=1.0, INFERRED=0.5); 0 when empty."""
            if not items_with_evidence:
                return 0
            verified = sum(1 for item in items_with_evidence if hasattr(item, 'status') and item.status == EvidenceStatus.VERIFIED)
            inferred = sum(1 for item in items_with_evidence if hasattr(item, 'status') and item.status == EvidenceStatus.INFERRED)
            total = len(items_with_evidence)
            return min(90, int((verified * 1.0 + inferred * 0.5) / total * 90))

        def calc_flow_confidence(flow_paths: List) -> int:
            """Ratio of statically resolved flow edges (capped at 90 — never claims runtime certainty)."""
            if not flow_paths:
                return 0
            edges = [e for fp in flow_paths for e in getattr(fp, "edges", [])]
            if not edges:
                return 0
            verified = sum(1 for e in edges if getattr(e, "status", "") == "STATIC_VERIFIED")
            inferred = sum(1 for e in edges if getattr(e, "status", "") in ("STATIC_INFERRED", "DYNAMIC_POSSIBLE"))
            return min(90, int((verified * 1.0 + inferred * 0.5) / len(edges) * 90))

        def status_to_confidence(status: EvidenceStatus) -> int:
            """Convert EvidenceStatus to qualitative-aligned static strength (capped at 90)."""
            mapping = {
                EvidenceStatus.VERIFIED: 85,
                EvidenceStatus.INFERRED: 55,
                EvidenceStatus.WEAK: 30,
                EvidenceStatus.UNKNOWN: 0,
            }
            return mapping.get(status, 0)

        # Database confidence ONLY from actual database implementation evidence
        db_confidence = 0
        if brain.database and brain.database.databases:
            db_confidence = status_to_confidence(brain.database.databases[0].status)

        tech_items = (brain.technology.frameworks + brain.technology.languages) if brain.technology else []
        api_endpoints = brain.apis.endpoints if brain.apis and brain.apis.endpoints else []
        domain_items = brain.domains.domains if brain.domains and brain.domains.domains else []
        flow_paths = brain.flows.paths if brain.flows and brain.flows.paths else []

        present_sections = sum(1 for has in [
            bool(brain.system_type and brain.system_type.confidence > 0),
            bool(brain.architecture and brain.architecture.confidence > 0),
            bool(tech_items),
            bool(domain_items),
            bool(api_endpoints),
            bool(flow_paths),
            bool(brain.database and brain.database.databases),
        ] if has)
        content_cov = round(present_sections / 7 * 100)

        return BlueprintConfidenceReport(
            overall=brain.system_type.confidence if brain.system_type else 0,
            repository_type=brain.system_type.confidence if brain.system_type else 0,
            architecture=brain.architecture.confidence if brain.architecture else 0,
            tech_stack=calc_confidence(tech_items) if tech_items else 0,
            services=calc_confidence(domain_items) if domain_items else 0,
            workflows=calc_flow_confidence(flow_paths),
            database=db_confidence,
            api=calc_confidence(api_endpoints) if api_endpoints else 0,
            domains=calc_confidence(domain_items) if domain_items else 0,
            content_coverage=content_cov,
            note="Confidence computed strictly from RepositoryBrain evidence provenance; 0% indicates no evidence detected for that section.",
        )

    def _map_evidence_report(self, brain: RepositoryBrain) -> BlueprintEvidenceReport:
        """Build evidence report from brain."""
        # Count total claims across all evidence
        total = 0
        validated = 0
        rejected = 0

        if brain.technology:
            for cat in ["languages", "frameworks", "databases", "infrastructure", "ai_ml", "queues", "orms"]:
                items = getattr(brain.technology, cat, [])
                total += len(items)
                validated += sum(1 for i in items if i.status in (EvidenceStatus.VERIFIED, EvidenceStatus.INFERRED))
                rejected += sum(1 for i in items if i.status == EvidenceStatus.UNKNOWN)

        if brain.apis:
            total += len(brain.apis.endpoints)
            validated += sum(1 for ep in brain.apis.endpoints if ep.status in (EvidenceStatus.VERIFIED, EvidenceStatus.INFERRED))
            rejected += sum(1 for ep in brain.apis.endpoints if ep.status == EvidenceStatus.UNKNOWN)

        return BlueprintEvidenceReport(
            total_claims=total,
            validated_claims=validated,
            rejected_claims=rejected,
            critic_notes=[],
        )

    def _map_risks(self, brain: RepositoryBrain) -> List[BlueprintRepositoryRisk]:
        """Map risks from impact analysis + dependencies."""
        risks = []

        # High blast radius from impact
        if brain.impact:
            br = brain.impact.blast_radius
            if br.get("direct_symbols", 0) > 20:
                risks.append(BlueprintRepositoryRisk(
                    category="high_coupling",
                    description=f"High blast radius: {br['direct_symbols']} direct symbols, {br['transitive_symbols']} transitive",
                    severity="high",
                    evidence=[
                        EvidenceRef(
                            source_type=EvidenceSourceType.IMPACT_ANALYSIS,
                            basis=f"blast_radius: {br}",
                        )
                    ],
                    impact="Changes may cascade widely",
                ))

        # README claims without implementation
        if brain.readme_claims:
            for claim in brain.readme_claims:
                if claim.status == EvidenceStatus.UNKNOWN and claim.implementation_evidence == []:
                    risks.append(BlueprintRepositoryRisk(
                        category="undocumented_claim",
                        description=f"README claim not backed by implementation: {claim.claim[:100]}",
                        severity="medium",
                        evidence=[
                            EvidenceRef(
                                source_type=EvidenceSourceType.README,
                                basis=f"README claim: {claim.claim}",
                            )
                        ],
                        impact="Documentation may be misleading",
                    ))

        return risks[:10]

    def _map_gaps(self, brain: RepositoryBrain, repository: Optional[Repository] = None) -> List[BlueprintGapItem]:
        """Map gaps from evidence coverage."""
        gaps = []

        # Explicitly report unsupported AST parser languages (e.g. Go)
        if repository and repository.primary_language:
            from app.services.ingestion_service import LANGUAGES_WITH_PARSERS
            if repository.primary_language.lower() not in LANGUAGES_WITH_PARSERS:
                gaps.append(BlueprintGapItem(
                    category="unsupported_language",
                    description=(
                        f"AST parsing is unsupported for primary language '{repository.primary_language}' "
                        f"in this RepoBrain build; symbol graph, caller impact analysis, and execution flow tracing are unavailable."
                    ),
                    severity="high",
                    evidence=[
                        EvidenceRef(
                            source_type=EvidenceSourceType.AST,
                            basis=f"Supported AST parsers: {sorted(LANGUAGES_WITH_PARSERS)}; repository primary_language={repository.primary_language}",
                        )
                    ],
                ))

        # Tests detected vs runtime code coverage (never conflate the two)
        if repository and self.db:
            try:
                from app.db.models.file import File
                from app.agents.test_agent import _is_test_file
                repo_paths = [
                    p for (p,) in self.db.query(File.path).filter(
                        File.repository_id == repository.id,
                        File.is_vendor.is_(False),
                        File.is_generated.is_(False),
                    ).all()
                ]
                test_count = sum(1 for p in repo_paths if _is_test_file(p))
                if test_count == 0:
                    gaps.append(BlueprintGapItem(
                        category="tests_not_detected",
                        description=(
                            "No executable test files detected via static path/filename conventions. "
                            "Runtime test execution and code coverage were not measured."
                        ),
                        severity="medium",
                        evidence=[
                            EvidenceRef(
                                source_type=EvidenceSourceType.AST,
                                basis=f"Scanned {len(repo_paths)} repository files; 0 matched test file conventions.",
                            )
                        ],
                    ))
                else:
                    gaps.append(BlueprintGapItem(
                        category="coverage_not_measured",
                        description=(
                            f"Tests detected: {test_count} test file(s). "
                            "Runtime test execution and code coverage are not measured (static analysis only)."
                        ),
                        severity="low",
                        evidence=[
                            EvidenceRef(
                                source_type=EvidenceSourceType.AST,
                                basis=f"Scanned {len(repo_paths)} repository files; {test_count} matched test file conventions.",
                            )
                        ],
                    ))
            except Exception as _gap_err:
                logger.debug("Blueprint test gap check skipped: %s", _gap_err)

        # Missing API docs
        if brain.apis and brain.apis.total_endpoints > 0:
            if not any(ep.framework for ep in brain.apis.endpoints):
                gaps.append(BlueprintGapItem(
                    category="api_documentation",
                    description="API endpoints lack framework identification for auto-documentation",
                    severity="low",
                    evidence=[
                        EvidenceRef(
                            source_type=EvidenceSourceType.API_DETECTION,
                            basis="No framework detected for API endpoints",
                        )
                    ],
                ))

        # Missing database migrations
        if brain.database:
            has_migrations = any(db.migrations for db in brain.database.databases)
            if not has_migrations:
                gaps.append(BlueprintGapItem(
                    category="database_migrations",
                    description="No database migration files detected",
                    severity="medium",
                    evidence=[
                        EvidenceRef(
                            source_type=EvidenceSourceType.DATABASE,
                            basis="Database models found but no migration files",
                        )
                    ],
                ))

        return gaps[:10]

    # =========================================================================
    # BACKWARD-COMPAT MAPPING
    # =========================================================================

    def _map_project_overview(
        self, repo_overview: BlueprintRepositoryOverview, arch: BlueprintArchitectureAnalysis
    ) -> BlueprintProjectOverview:
        return BlueprintProjectOverview(
            project_type=repo_overview.type or "Software Project",
            architecture_style=arch.primary_pattern,
            primary_language="",  # Would need language from tech stack
            description=repo_overview.description or "",
            repository_url=repo_overview.repository_url or "",
            detection_confidence=f"{repo_overview.type_confidence or 50}%",
        )

    def _map_major_modules(self, domains: List[BlueprintDomainItem]) -> List[BlueprintMajorModule]:
        return [
            BlueprintMajorModule(
                name=d.name,
                purpose=d.description or f"Domain: {d.name}",
                directory="/".join(d.entry_files[0].split("/")[:-1]) if d.entry_files else "",
                file_count=len(d.files),
                key_files=d.entry_files[:3],
                languages=[],
                has_tests=False,
            )
            for d in domains[:8]
        ]

    def _map_system_components(
        self, services: List[BlueprintServiceItem], apis: List[BlueprintAPIEndpoint], database: BlueprintDatabaseArchitecture
    ) -> BlueprintSystemComponents:
        return BlueprintSystemComponents(
            services=[{"name": s.name, "purpose": s.purpose or ""} for s in services[:5]],
            apis=[{"name": a.path, "path": a.path} for a in apis[:8]],
            databases=[{"name": database.db_type or "", "type": "database"}] if database.db_type else [],
            storage=[],
            background_jobs=[
                {"name": s.name, "path": s.file or ""}
                for s in services
                if any(k in s.name.lower() for k in ("worker", "task", "job", "celery", "queue"))
            ][:5],
        )

    def _map_onboarding(self, brain: RepositoryBrain, llm_data: Dict) -> BlueprintOnboardingGuide:
        # Get entrypoints from flows
        entrypoints = brain.flows.entry_points[:5] if brain.flows else []
        return BlueprintOnboardingGuide(
            recommended_reading_order=entrypoints[:3] + ([brain.architecture.supporting_files[0]] if brain.architecture and brain.architecture.supporting_files else []),
            recommended_modules=[d.name for d in brain.domains.domains[:5]] if brain.domains else [],
            high_attention_files=brain.architecture.supporting_files[:3] if brain.architecture else [],
            notes=llm_data.get("rebuild_summary", "Study the service layer and API routes to understand system flow."),
        )

    def _map_build_plan(
        self,
        tech: BlueprintTechnologyStack,
        arch: BlueprintArchitectureAnalysis,
        domains: List[BlueprintDomainItem],
        services: List[BlueprintServiceItem],
        apis: List[BlueprintAPIEndpoint],
    ) -> List[BlueprintBuildPlanStep]:
        steps = []
        n = 1

        be = [item.name for item in tech.frameworks if item.category in ("framework", "backend_framework")][:3]
        fe = [item.name for item in tech.frameworks if "frontend" in item.category.lower()] or []
        dbs = [item.name for item in tech.databases]
        ai = [item.name for item in tech.ai_ml] or []

        steps.append(BlueprintBuildPlanStep(step=n, title="Project Scaffolding",
            description=f"Initialize repo structure reflecting verified domains ({', '.join(d.name for d in domains[:4]) or 'core modules'}).",
            files_to_create=["README.md", ".env.example"]))
        n += 1

        if be:
            steps.append(BlueprintBuildPlanStep(step=n, title=f"Backend Setup ({', '.join(be)})",
                description=f"Initialize {', '.join(be)} using the verified repository architecture and configuration variables.",
                files_to_create=["main entrypoint", "configuration module"]))
            n += 1

        if dbs:
            steps.append(BlueprintBuildPlanStep(step=n, title=f"Database Layer ({', '.join(dbs)})",
                description=f"Set up verified persistence ({', '.join(dbs)}) and data models matching source evidence.",
                files_to_create=["database session", "data models"]))
            n += 1

        if services:
            svc_names = ", ".join(s.name for s in services[:4])
            steps.append(BlueprintBuildPlanStep(step=n, title="Service Layer",
                description=f"Implement verified modules/services: {svc_names}.",
                files_to_create=[s.file for s in services[:3] if getattr(s, "file", None)] or ["service modules"]))
            n += 1

        if apis:
            steps.append(BlueprintBuildPlanStep(step=n, title=f"API Layer ({len(apis)} endpoint declarations)",
                description=f"Implement the {len(apis)} verified endpoint declarations with matching methods, paths, and proxy targets.",
                files_to_create=sorted({a.handler_file for a in apis if a.handler_file})[:4] or ["route modules"]))
            n += 1

        if ai:
            steps.append(BlueprintBuildPlanStep(step=n, title=f"AI / Orchestration Layer ({', '.join(ai)})",
                description=f"Integrate verified AI/orchestration packages: {', '.join(ai)}.",
                files_to_create=["workflow / model routing modules"]))
            n += 1

        if fe:
            steps.append(BlueprintBuildPlanStep(step=n, title=f"Frontend ({', '.join(fe)})",
                description=f"Initialize {', '.join(fe)} and connect to backend endpoints.",
                files_to_create=["package.json", "app layout/pages"]))
            n += 1

        steps.append(BlueprintBuildPlanStep(step=n, title="Testing & Verification",
            description="Mirror the repository's detected test framework conventions. Coverage measurement requires sandbox execution.",
            files_to_create=["test suite matching repository conventions"]))

        return steps

    def _map_data_models(self, brain: RepositoryBrain) -> List[BlueprintDataModel]:
        """Map verified ORM/data model evidence to Blueprint data models."""
        models: List[BlueprintDataModel] = []
        if not brain.database or not brain.database.databases:
            return models
        seen: set[str] = set()
        for db_item in brain.database.databases:
            ev_file = ""
            if getattr(db_item, "evidence", None):
                ev_file = db_item.evidence[0].file or ""
            for model_name in (db_item.models or []):
                if not model_name or model_name in seen:
                    continue
                seen.add(model_name)
                models.append(BlueprintDataModel(
                    name=model_name,
                    type=db_item.orm or "orm_model",
                    file=ev_file,
                    fields=[],
                ))
        return models[:50]

    def _map_dependency_graph(self, brain: RepositoryBrain) -> BlueprintDependencyGraph:
        if not brain.dependencies:
            return BlueprintDependencyGraph()

        ext_packages = Counter()
        for dep in brain.dependencies.declared:
            ext_packages[dep.package] += 1

        return BlueprintDependencyGraph(
            file_dependencies=[],
            top_external_packages=[{"package": p, "usage_count": c} for p, c in ext_packages.most_common(20)],
            nodes=[],
            edges=[],
        )

    def _map_architecture_diagrams(self, brain: RepositoryBrain) -> BlueprintArchitectureDiagrams:
        dom_nodes = [{"id": f"dom_{i}", "label": d.name, "type": "domain",
                      "data": {"name": d.name}} for i, d in enumerate(brain.domains.domains[:10])] if brain.domains else []
        svc_nodes = [{"id": f"svc_{i}", "label": s.name, "type": "service",
                      "data": {"purpose": s.purpose, "domain": s.domain}} for i, s in enumerate(self._map_services(brain)[:10])]
        api_nodes = [{"id": f"api_{i}", "label": f"{a.method} {a.path[:30]}", "type": "api",
                      "data": {"handler": a.handler_symbol}} for i, a in enumerate(brain.apis.endpoints[:12])] if brain.apis else []

        return BlueprintArchitectureDiagrams(
            system_architecture={"nodes": dom_nodes, "edges": []},
            service_diagram={"nodes": svc_nodes, "edges": []},
            api_diagram={"nodes": api_nodes, "edges": []},
            dependency_diagram={"nodes": [], "edges": []},
        )

    def _map_rebuild_prompts(
        self,
        repo_overview: BlueprintRepositoryOverview,
        arch: BlueprintArchitectureAnalysis,
        tech: BlueprintTechnologyStack,
        domains: List[BlueprintDomainItem],
        services: List[BlueprintServiceItem],
        apis: List[BlueprintAPIEndpoint],
        database: BlueprintDatabaseArchitecture,
        env_vars: List[BlueprintEnvironmentVariable],
        llm_data: Dict,
    ) -> BlueprintRebuildPrompts:
        be = ", ".join([item.name for item in tech.frameworks if item.category in ("framework", "backend_framework")][:3])
        fe = ", ".join([item.name for item in tech.frameworks if "frontend" in item.category.lower()][:3])
        db = ", ".join([item.name for item in tech.databases[:3]])
        ai = ", ".join([item.name for item in tech.ai_ml[:4]])
        lang_list = ", ".join([item.name for item in tech.languages[:4]])

        top_domains = "\n".join(f"  - {d.name}: {d.description}" for d in domains[:6])
        top_services = "\n".join(f"  - {s.name}: {s.purpose}" for s in services[:8])
        top_apis = "\n".join(
            f"  {a.method:6} {a.path} ({a.handler_file or 'file not resolved'}{':' + str(a.handler_line) if a.handler_line else ''})"
            for a in apis[:30]
        )
        top_tables = "\n".join(f"  - {t['name']}" for t in database.tables[:8])
        top_env = "\n".join(f"  {e.name}=<{e.category}>" for e in env_vars[:20])
        rebuild_summary = llm_data.get(
            "rebuild_summary",
            f"Rebuild this {repo_overview.type or 'repository'} using its verified components and architecture.",
        )

        schema_section = f"## Observed Persistence / Tables\n{top_tables}" if top_tables else ""
        api_section = f"## Observed API Endpoint Declarations\n```\n{top_apis}\n```" if apis else ""
        env_section = f"## Environment Variable Names (Values Redacted)\n```\n{top_env}\n```" if env_vars else ""

        steps = [f"1. Set up project scaffold ({lang_list or be or 'matching repository language'})"]
        step_num = 2
        if db:
            steps.append(f"{step_num}. Configure verified persistence ({db})")
            step_num += 1
        if services:
            steps.append(f"{step_num}. Implement core modules/services: {', '.join(s.name for s in services[:4])}")
            step_num += 1
        if apis:
            steps.append(f"{step_num}. Implement verified API endpoint declarations ({len(apis)} observed)")
            step_num += 1
        if fe:
            steps.append(f"{step_num}. Build frontend with {fe}")
            step_num += 1
        if env_vars:
            steps.append(f"{step_num}. Configure required environment variables (do not commit values)")
            step_num += 1
        steps.append(f"{step_num}. Add automated tests matching the repository's existing test framework")

        stack_lines = [
            f"- Languages: {lang_list}" if lang_list else "",
            f"- Backend / Core: {be}" if be else "",
            f"- Frontend: {fe}" if fe else "",
            f"- Database (verified active): {db}" if db else "- Database: None statically verified",
            f"- AI / Orchestration: {ai}" if ai else "",
        ]
        criteria_lines = [
            f"- All {len(apis)} observed API endpoint declarations behave according to source contracts" if apis else "",
            f"- Persistence layer matches verified {db} usage" if db else "",
            "- Frontend builds and connects to backend endpoints" if fe else "",
            "- Relevant automated tests pass" if services else "",
        ]

        base_prompt = f"""# Rebuild Prompt: {repo_overview.repository_url.split('/')[-1] if repo_overview.repository_url else 'this system'}

## System Type
{repo_overview.type or 'Unknown'} — {repo_overview.description or 'Description not available from static evidence'}

## Architecture Pattern
{arch.primary_pattern or 'Unknown'}: {arch.description or ''}

## Verified Technology Stack
{chr(10).join(line for line in stack_lines if line)}

## Domains / Modules
{top_domains or '  - Not resolved from static evidence'}

## Observed Services / Components
{top_services or '  - Not resolved from static evidence'}

{api_section}

{schema_section}

{env_section}

## Implementation Summary (Observed)
{rebuild_summary}

## Steps
{chr(10).join(steps)}

## Acceptance Criteria
{chr(10).join(line for line in criteria_lines if line) or '- Implementation matches verified repository contracts'}

## Static Analysis Limitations
- Optional or environment-specific services not configured in source are marked unknown rather than assumed.
- Runtime deployment details (Docker, cloud targets, health checks) are only included when observed in repository manifests.
"""

        import re
        base_prompt = re.sub(r'\n{3,}', '\n\n', base_prompt)

        return BlueprintRebuildPrompts(
            base_prompt=base_prompt,
            cursor_prompt=f"@workspace\n\n{base_prompt}",
            kiro_prompt=f"Build the following system:\n\n{base_prompt}",
            claude_prompt=f"<task>Rebuild {repo_overview.repository_url.split('/')[-1] if repo_overview.repository_url else 'this system'} from scratch</task>\n<blueprint>\n{base_prompt}\n</blueprint>",
            openai_prompt=f"You are a senior engineer. Rebuild:\n\n{base_prompt}",
            prompt_length=len(base_prompt),
        )

    def _map_database_schema(self, database: BlueprintDatabaseArchitecture) -> BlueprintDatabaseSchema:
        return BlueprintDatabaseSchema(
            db_type=database.db_type,
            tables=database.tables,
            total_tables=database.total_tables,
            entity_diagram=database.entity_diagram,
            relationships=database.relationships,
        )

    def _map_metadata(
        self,
        brain: RepositoryBrain,
        confidence_report: BlueprintConfidenceReport,
        evidence_report: BlueprintEvidenceReport,
        risks: List[BlueprintRepositoryRisk],
        gaps: List[BlueprintGapItem],
        domains: List[BlueprintDomainItem],
        services: List[BlueprintServiceItem],
        apis: List[BlueprintAPIEndpoint],
        data_models: List[BlueprintDataModel],
        env_vars: List[BlueprintEnvironmentVariable],
        database: BlueprintDatabaseArchitecture,
    ) -> BlueprintMetadata:
        return BlueprintMetadata(
            total_files=brain.identity.total_files if brain.identity else 0,
            total_edges=brain.symbols.calls_edges.value if brain.symbols and brain.symbols.calls_edges.value else 0,
            test_ratio=0.0,
            languages=[item.name for item in brain.technology.languages[:5]] if brain.technology else [],
            architecture_style=brain.architecture.pattern if brain.architecture else "UNKNOWN",
            project_type=brain.system_type.type if brain.system_type else "Software Project",
            apis_detected=len(apis),
            models_detected=len(data_models),
            tables_detected=database.total_tables,
            env_vars_detected=len(env_vars),
            risks_detected=len(risks),
            gaps_detected=len(gaps),
            domains_detected=len(domains),
            services_detected=len(services),
            content_coverage_pct=60,
            overall_confidence=confidence_report.overall,
        )

    # =========================================================================
    # LLM ENHANCEMENT - Only narrative, never facts
    # =========================================================================

    def _enhance_with_llm(
        self, repository: Repository, brain: RepositoryBrain
    ) -> Dict[str, Any]:
        """Use LLM only for narrative enhancement of validated facts."""
        provider = self._get_llm_provider()
        if not provider:
            return {"model": "unavailable", "status": "LLM_UNAVAILABLE"}

        # Build context from RepositoryBrain (validated facts only)
        tech = brain.technology
        arch = brain.architecture
        domains = brain.domains
        services = self._map_services(brain)
        system_type = brain.system_type

        context = f"""Repository: {repository.repo_url}
Type: {system_type.type if system_type else 'UNKNOWN'} (confidence: {system_type.confidence if system_type else 0}%)
Architecture: {arch.pattern if arch else 'UNKNOWN'} — {arch.confidence if arch else 0}% confidence
Languages: {', '.join([item.name for item in tech.languages[:4]]) if tech else 'unknown'}
Backend: {', '.join([item.name for item in tech.frameworks[:3]]) if tech else 'unknown'}
AI/ML: {', '.join([item.name for item in tech.ai_ml[:3]]) if tech else 'none'}
Databases: {', '.join([item.name for item in tech.databases[:3]]) if tech else 'none'}
Domains: {', '.join([d.name for d in domains.domains[:8]]) if domains else 'none'}
Top Services: {', '.join([s.name for s in services[:6]])}
Files: {brain.identity.total_files if brain.identity else 'unknown'}
"""

        system_prompt = (
            "You are a software architect. Given repository intelligence data with FULL PROVENANCE, "
            "generate concise narrative descriptions. "
            "Return valid JSON only. No markdown fences."
            "DO NOT add factual claims - only explain/describe what is already verified."
        )
        user_prompt = context + """
Return JSON:
{
  "repository_description": "2-3 sentence description of what this software actually does",
  "architecture_description": "1-2 sentence technical architecture description",
  "rebuild_summary": "3-4 sentence summary of how to rebuild this system"
}"""
        try:
            raw = provider.answer(system_prompt, user_prompt, json_mode=True, timeout=90.0).strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```[a-z]*\n?", "", raw)
                raw = re.sub(r"\n?```$", "", raw)
            parsed = json.loads(raw)
            parsed["model"] = provider.model_name
            parsed["status"] = "success"
            return parsed
        except Exception as e:
            logger.warning(f"LLM enhancement failed: {e}")
            return {"model": provider.model_name, "status": f"failed: {e}"}

    # =========================================================================
    # UTILITIES
    # =========================================================================

    @staticmethod
    def _sanitize_for_json(obj: Any) -> Any:
        """Recursively remove control characters from all strings."""
        if isinstance(obj, str):
            return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', obj)
        if isinstance(obj, dict):
            return {k: BlueprintService._sanitize_for_json(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [BlueprintService._sanitize_for_json(i) for i in obj]
        return obj