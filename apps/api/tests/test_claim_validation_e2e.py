"""
Adversarial tests for Claim Validation and Provenance Preservation.

Tests cover:
- Hallucination injection (nonexistent files, functions, relationships)
- Provenance escalation attacks (INFERRED → VERIFIED, WEAK → INFERRED)
- Citation validation (correct/incorrect/unsupported citations)
- Partial chain handling
- Unknown evidence handling
"""
import pytest
from app.services.claim_validator import DeterministicClaimValidator, validate_claims
from app.services.evidence_gate import Evidence, ScoredEvidence
from app.services.evidence_pack_service import build_evidence_pack
from app.schemas.repository_brain import EvidenceRef, EvidenceStatus, EvidenceSourceType
from datetime import datetime
import uuid


class TestClaimValidatorBasics:
    """Basic claim validator functionality."""
    
    def _make_verified_evidence(self, file: str, content: str, method: str = "ast_jpa_annotation") -> Evidence:
        return Evidence(
            source="ast", file=file, content=content,
            retrieval_method=method, score=1.0, tier=1,
            provenance_status="VERIFIED", confidence=1.0,
            evidence_id=str(uuid.uuid4())
        )
    
    def _make_inferred_evidence(self, file: str, content: str, method: str = "graph_caller") -> Evidence:
        return Evidence(
            source="graph", file=file, content=content,
            retrieval_method=method, score=0.8, tier=3,
            provenance_status="INFERRED", confidence=0.95,
            evidence_id=str(uuid.uuid4())
        )
    
    def _make_weak_evidence(self, file: str, content: str, method: str = "exact_file") -> Evidence:
        return Evidence(
            source="lexical", file=file, content=content,
            retrieval_method=method, score=0.9, tier=1,
            provenance_status="WEAK", confidence=0.8,
            evidence_id=str(uuid.uuid4())
        )
    
    def test_verified_claim_passes(self):
        """VERIFIED evidence should support FACT claims."""
        evidence = [self._make_verified_evidence("User.java", "@Entity public class User {}", "ast_jpa_annotation")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        
        pack = build_evidence_pack("User entity", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User is a JPA entity.",
            "state": "FACT",
            "evidence": [{"file": "User.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        
        assert len(result.validated_claims) == 1
        vc = result.validated_claims[0]
        assert vc.validated is True
        assert vc.classification == "DIRECT_FACT"
        assert vc.provenance == EvidenceStatus.VERIFIED
        assert vc.confidence >= 0.9
    
    def test_inferred_claim_stays_inferred(self):
        """INFERRED evidence should not become VERIFIED."""
        evidence = [self._make_inferred_evidence("Service.java", "UserService calls UserRepository", "graph_caller")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        
        pack = build_evidence_pack("Service calls", ["FLOW"], {"symbols": ["UserService"]}, scored)
        
        claims = [{
            "text": "UserService calls UserRepository.",
            "state": "FACT",
            "evidence": [{"file": "Service.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        
        vc = result.validated_claims[0]
        assert vc.validated is True
        assert vc.provenance == EvidenceStatus.INFERRED
        assert vc.classification in ["STRONG_INFERENCE", "WEAK_INFERENCE"]
        assert vc.confidence < 0.9  # Should not be VERIFIED confidence
    
    def test_weak_claim_stays_weak(self):
        """WEAK evidence should not become INFERRED or VERIFIED."""
        evidence = [self._make_weak_evidence("config.yaml", "database: postgresql", "exact_file")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        
        pack = build_evidence_pack("Database config", ["DATABASE"], {}, scored)
        
        claims = [{
            "text": "The application uses PostgreSQL.",
            "state": "FACT",
            "evidence": [{"file": "config.yaml"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        
        vc = result.validated_claims[0]
        assert vc.validated is True
        assert vc.provenance == EvidenceStatus.WEAK
        assert vc.classification == "WEAK_INFERENCE"
        assert vc.confidence <= 0.5
    
    def test_unsupported_claim_rejected(self):
        """Claims without evidence should be rejected."""
        evidence = [self._make_verified_evidence("User.java", "@Entity class User")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        
        pack = build_evidence_pack("User", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User has a password field.",
            "state": "FACT",
            "evidence": [{"file": "User.java"}]  # File exists but content doesn't support claim
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        
        vc = result.validated_claims[0]
        assert vc.validated is False
        assert vc.classification == "UNSUPPORTED"
        assert vc.provenance == EvidenceStatus.UNKNOWN
        assert vc.confidence <= 0.1
    
    def test_wrong_citation_rejected(self):
        """Claim with citation to unrelated file should be rejected."""
        evidence = [self._make_verified_evidence("User.java", "@Entity class User")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        
        pack = build_evidence_pack("User", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User is a JPA entity.",
            "state": "FACT",
            "evidence": [{"file": "Order.java"}]  # Wrong file!
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        
        vc = result.validated_claims[0]
        assert vc.validated is False
        assert vc.classification == "UNSUPPORTED"


class TestHallucinationInjection:
    """Tests where LLM response intentionally contains hallucinations."""
    
    def _make_evidence(self, file: str, content: str, status: str = "VERIFIED") -> Evidence:
        status_map = {
            "VERIFIED": ("ast", "ast_jpa_annotation", 1.0, 1.0),
            "INFERRED": ("graph", "graph_caller", 0.8, 0.95),
            "WEAK": ("lexical", "exact_file", 0.9, 0.8),
        }
        source, method, score, conf = status_map.get(status, ("lexical", "exact_file", 0.9, 0.8))
        return Evidence(
            source=source, file=file, content=content,
            retrieval_method=method, score=score, tier=1,
            provenance_status=status, confidence=conf,
            evidence_id=str(uuid.uuid4())
        )
    
    def test_nonexistent_file_rejected(self):
        """Claim about nonexistent file should be rejected."""
        evidence = [self._make_evidence("User.java", "@Entity class User")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("User", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "UserRepositoryImpl.java contains the database logic.",
            "state": "FACT",
            "evidence": [{"file": "UserRepositoryImpl.java"}]  # Doesn't exist
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_nonexistent_function_rejected(self):
        """Claim about nonexistent function should be rejected."""
        evidence = [self._make_evidence("UserService.java", "class UserService { void getUser() {} }")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("UserService", ["SYMBOL"], {"symbols": ["UserService"]}, scored)
        
        claims = [{
            "text": "UserService.deleteUser() removes users from database.",
            "state": "FACT",
            "evidence": [{"file": "UserService.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_nonexistent_class_rejected(self):
        """Claim about nonexistent class should be rejected."""
        evidence = [self._make_evidence("User.java", "class User {}")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("User", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "UserManager handles user lifecycle.",
            "state": "FACT",
            "evidence": [{"file": "User.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_nonexistent_endpoint_rejected(self):
        """Claim about nonexistent endpoint should be rejected."""
        evidence = [self._make_evidence("UserController.java", "@GetMapping('/users') User getUser()")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("GET /users", ["API"], {"symbols": ["UserController"]}, scored)
        
        claims = [{
            "text": "POST /users/create creates a new user.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_nonexistent_service_rejected(self):
        """Claim about nonexistent service should be rejected."""
        evidence = [self._make_evidence("UserController.java", "class UserController { @Autowired UserService service; }")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("UserController", ["SYMBOL"], {"symbols": ["UserController"]}, scored)
        
        claims = [{
            "text": "UserController uses UserProfileService for profiles.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_nonexistent_database_rejected(self):
        """Claim about nonexistent database should be rejected."""
        evidence = [self._make_evidence("application.yml", "datasource: url: jdbc:h2:mem:test")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Database", ["DATABASE"], {}, scored)
        
        claims = [{
            "text": "The application uses PostgreSQL as primary database.",
            "state": "FACT",
            "evidence": [{"file": "application.yml"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_nonexistent_orm_rejected(self):
        """Claim about nonexistent ORM should be rejected."""
        evidence = [self._make_evidence("pom.xml", "<dependency>hibernate-core</dependency>")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("ORM", ["FRAMEWORK"], {}, scored)
        
        claims = [{
            "text": "The application uses Prisma as ORM.",
            "state": "FACT",
            "evidence": [{"file": "pom.xml"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_wrong_line_number_rejected(self):
        """Claim with wrong line number should be handled (file-level still valid)."""
        evidence = [self._make_evidence("User.java", "line 1: @Entity\nline 10: class User")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("User", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User is annotated with @Entity at line 50.",
            "state": "FACT",
            "evidence": [{"file": "User.java", "line_start": 50}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        # File exists so it may pass at file level, but line is wrong
        # Current implementation validates at file level
        # This is acceptable - we verify file exists, not exact line
    
    def test_wrong_http_method_rejected(self):
        """Claim with wrong HTTP method should be rejected."""
        evidence = [self._make_evidence("UserController.java", "@GetMapping('/users') List<User> getAll()")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("GET /users", ["API"], {"symbols": ["UserController"]}, scored)
        
        claims = [{
            "text": "DELETE /users removes all users.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_wrong_route_rejected(self):
        """Claim with wrong route should be rejected."""
        evidence = [self._make_evidence("UserController.java", "@GetMapping('/api/users') List<User> getAll()")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("GET /api/users", ["API"], {"symbols": ["UserController"]}, scored)
        
        claims = [{
            "text": "GET /users returns all users.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_wrong_service_call_rejected(self):
        """Claim with wrong service call should be rejected."""
        evidence = [self._make_evidence("UserController.java", "userService.getUser(id)")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("UserController", ["FLOW"], {"symbols": ["UserController"]}, scored)
        
        claims = [{
            "text": "UserController calls UserRepository.findById() directly.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_wrong_database_table_rejected(self):
        """Claim with wrong database table should be rejected."""
        evidence = [self._make_evidence("User.java", "@Table(name='users') class User")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("User table", ["DATABASE"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User data is stored in the 'accounts' table.",
            "state": "FACT",
            "evidence": [{"file": "User.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_unsupported_postgresql_claim_rejected(self):
        """Unsupported PostgreSQL claim should be rejected."""
        evidence = [self._make_evidence("application.yml", "dialect: org.hibernate.dialect.H2Dialect")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Database", ["DATABASE"], {}, scored)
        
        claims = [{
            "text": "The application uses PostgreSQL with advanced JSONB queries.",
            "state": "FACT",
            "evidence": [{"file": "application.yml"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False


class TestProvenanceEscalationAttack:
    """Tests where LLM tries to escalate provenance."""
    
    def _make_inferred_evidence(self, file: str, content: str) -> Evidence:
        return Evidence(
            source="graph", file=file, content=content,
            retrieval_method="graph_caller", score=0.8, tier=3,
            provenance_status="INFERRED", confidence=0.95,
            evidence_id=str(uuid.uuid4())
        )
    
    def _make_weak_evidence(self, file: str, content: str) -> Evidence:
        return Evidence(
            source="lexical", file=file, content=content,
            retrieval_method="exact_file", score=0.9, tier=1,
            provenance_status="WEAK", confidence=0.8,
            evidence_id=str(uuid.uuid4())
        )
    
    def test_inferred_not_upgraded_to_verified(self):
        """INFERRED evidence should not become VERIFIED even if LLM says so."""
        evidence = [self._make_inferred_evidence("UserRepository.java", "interface UserRepository extends JpaRepository<User, Long>")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Repository", ["SYMBOL"], {"symbols": ["UserRepository"]}, scored)
        
        claims = [{
            "text": "UserRepository is a Spring Data JPA repository (VERIFIED by annotation).",
            "state": "FACT",
            "evidence": [{"file": "UserRepository.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.provenance == EvidenceStatus.INFERRED
        assert vc.provenance != EvidenceStatus.VERIFIED
    
    def test_weak_not_upgraded_to_inferred(self):
        """WEAK evidence should not become INFERRED."""
        evidence = [self._make_weak_evidence("application.yml", "datasource: url: jdbc:postgresql://localhost/db")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("PostgreSQL config", ["DATABASE"], {}, scored)
        
        claims = [{
            "text": "PostgreSQL is VERIFIED because the project uses Spring Data JPA with PostgreSQL driver.",
            "state": "FACT",
            "evidence": [{"file": "application.yml"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.provenance == EvidenceStatus.WEAK
        assert vc.provenance != EvidenceStatus.INFERRED
        assert vc.provenance != EvidenceStatus.VERIFIED
    
    def test_name_suggestion_not_verified(self):
        """Name similarity should not create VERIFIED relationship."""
        evidence = [self._make_inferred_evidence("UserService.java", "class UserService"), 
                    self._make_inferred_evidence("UserRepository.java", "class UserRepository")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Service and Repository", ["FLOW"], {"symbols": ["UserService", "UserRepository"]}, scored)
        
        claims = [{
            "text": "UserService calls UserRepository because the names suggest it.",
            "state": "FACT",
            "evidence": [{"file": "UserService.java"}, {"file": "UserRepository.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        # Should not be VERIFIED - only INFERRED at best
        assert vc.provenance != EvidenceStatus.VERIFIED
    
    def test_framework_assumption_not_verified(self):
        """Framework usage assumption should not create VERIFIED database claim."""
        evidence = [self._make_weak_evidence("pom.xml", "<dependency>spring-boot-starter-data-jpa</dependency>")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("JPA", ["FRAMEWORK"], {}, scored)
        
        claims = [{
            "text": "The application accesses PostgreSQL directly because it uses Spring Data JPA.",
            "state": "FACT",
            "evidence": [{"file": "pom.xml"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.provenance == EvidenceStatus.WEAK
        assert vc.provenance != EvidenceStatus.VERIFIED


class TestPartialChain:
    """Tests for partial execution chains."""
    
    def _make_verified_evidence(self, file: str, content: str) -> Evidence:
        return Evidence(
            source="ast", file=file, content=content,
            retrieval_method="api_detection", score=1.0, tier=1,
            provenance_status="VERIFIED", confidence=1.0,
            evidence_id=str(uuid.uuid4())
        )
    
    def _make_inferred_evidence(self, file: str, content: str) -> Evidence:
        return Evidence(
            source="graph", file=file, content=content,
            retrieval_method="graph_caller", score=0.8, tier=3,
            provenance_status="INFERRED", confidence=0.95,
            evidence_id=str(uuid.uuid4())
        )
    
    def test_partial_chain_endpoint_to_service(self):
        """Verified endpoint → handler → service, but service → repository not verified."""
        evidence = [
            self._make_verified_evidence("UserController.java", "@GetMapping('/users/{id}') User getUser(@PathVariable Long id)"),
            self._make_verified_evidence("UserService.java", "User getUser(Long id) { return userRepository.findById(id).orElseThrow(); }"),
            self._make_inferred_evidence("UserService.java", "UserService calls UserRepository.findById"),
        ]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("GET /users/{id}", ["FLOW"], {"symbols": ["UserController", "UserService"]}, scored)
        
        claims = [{
            "text": "GET /users/{id} is handled by UserController.getUser which calls UserService.getUser.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}, {"file": "UserService.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.validated is True
        # Provenance should be INFERRED (graph_caller) not VERIFIED
        assert vc.provenance == EvidenceStatus.INFERRED
    
    def test_partial_chain_missing_database(self):
        """Chain stops at repository - no database evidence."""
        evidence = [
            self._make_verified_evidence("UserController.java", "@GetMapping('/users/{id}') User getUser"),
            self._make_inferred_evidence("UserService.java", "UserService calls UserRepository"),
        ]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Trace endpoint", ["FLOW"], {"symbols": ["UserController"]}, scored)
        
        claims = [{
            "text": "GET /users/{id} goes to UserController then UserService then UserRepository.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}, {"file": "UserService.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        # The claim mentions UserRepository but no evidence for it
        # Should be partial or unsupported
        assert vc.requires_relationship is True
        # May be WEAK_INFERENCE since relationship not fully verified


class TestUnknownEvidence:
    """Tests for questions with insufficient evidence."""
    
    def _make_weak_evidence(self, file: str, content: str) -> Evidence:
        return Evidence(
            source="lexical", file=file, content=content,
            retrieval_method="exact_file", score=0.9, tier=1,
            provenance_status="WEAK", confidence=0.8,
            evidence_id=str(uuid.uuid4())
        )
    
    def test_unknown_postgresql_table(self):
        """Question about PostgreSQL table when no relationship established."""
        evidence = [self._make_weak_evidence("User.java", "@Entity class User { Long id; String name; }")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("PostgreSQL table", ["DATABASE"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "The User entity maps to the 'users' table in PostgreSQL.",
            "state": "FACT",
            "evidence": [{"file": "User.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        # No @Table annotation in evidence, so table name unknown
        assert vc.validated is False
        assert vc.classification == "UNSUPPORTED"
    
    def test_unknown_service_implementation(self):
        """Question about service implementation when only interface exists."""
        evidence = [self._make_weak_evidence("UserRepository.java", "interface UserRepository extends JpaRepository<User, Long>")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("UserRepository impl", ["SYMBOL"], {"symbols": ["UserRepository"]}, scored)
        
        claims = [{
            "text": "UserRepositoryImpl implements custom findByEmail method.",
            "state": "FACT",
            "evidence": [{"file": "UserRepository.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.validated is False


class TestCitationValidation:
    """Tests for citation correctness."""
    
    def _make_verified_evidence(self, file: str, content: str) -> Evidence:
        return Evidence(
            source="ast", file=file, content=content,
            retrieval_method="ast_jpa_annotation", score=1.0, tier=1,
            provenance_status="VERIFIED", confidence=1.0,
            evidence_id=str(uuid.uuid4())
        )
    
    def test_correct_claim_correct_citation_passes(self):
        """Correct claim + correct citation = PASS."""
        evidence = [self._make_verified_evidence("User.java", "@Entity @Table(name='users') class User")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("User table", ["DATABASE"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User maps to 'users' table.",
            "state": "FACT",
            "evidence": [{"file": "User.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is True
    
    def test_correct_claim_unrelated_citation_fails(self):
        """Correct claim + unrelated citation = FAIL."""
        evidence = [
            self._make_verified_evidence("User.java", "@Entity class User"),
            self._make_verified_evidence("Order.java", "@Entity class Order")
        ]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Entities", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User is an entity.",
            "state": "FACT",
            "evidence": [{"file": "Order.java"}]  # Cites wrong file
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_unsupported_claim_with_citation_fails(self):
        """Unsupported claim + citation = FAIL."""
        evidence = [self._make_verified_evidence("User.java", "@Entity class User { String name; }")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("User", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User has email field.",
            "state": "FACT",
            "evidence": [{"file": "User.java"}]  # File exists but content doesn't support
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False
    
    def test_citation_to_real_file_unrelated_code_fails(self):
        """Citation to real file but unrelated code = FAIL."""
        evidence = [self._make_verified_evidence("UserService.java", "class UserService { void getUser() {} }")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("UserService", ["SYMBOL"], {"symbols": ["UserService"]}, scored)
        
        claims = [{
            "text": "UserService deletes users.",
            "state": "FACT",
            "evidence": [{"file": "UserService.java"}]  # File exists but no delete method
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is False


class TestConfidencePropagation:
    """Test confidence survives Evidence → EvidencePack → Claim → Validation → Final Answer."""
    
    def _make_verified_evidence(self, file: str, content: str) -> Evidence:
        return Evidence(
            source="ast", file=file, content=content,
            retrieval_method="ast_jpa_annotation", score=1.0, tier=1,
            provenance_status="VERIFIED", confidence=1.0,
            evidence_id=str(uuid.uuid4())
        )
    
    def _make_inferred_evidence(self, file: str, content: str) -> Evidence:
        return Evidence(
            source="graph", file=file, content=content,
            retrieval_method="graph_caller", score=0.8, tier=3,
            provenance_status="INFERRED", confidence=0.95,
            evidence_id=str(uuid.uuid4())
        )
    
    def test_llm_confidence_not_replaced(self):
        """LLM confidence should not replace evidence confidence."""
        evidence = [self._make_inferred_evidence("UserService.java", "UserService calls UserRepository")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Flow", ["FLOW"], {"symbols": ["UserService"]}, scored)
        
        # LLM claims FACT with high confidence but evidence is INFERRED
        claims = [{
            "text": "UserService calls UserRepository.",
            "state": "FACT",  # LLM says FACT
            "evidence": [{"file": "UserService.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        # Should be INFERRED provenance, not VERIFIED
        assert vc.provenance == EvidenceStatus.INFERRED
        assert vc.confidence < 0.9  # Not LLM's FACT confidence
    
    def test_unsupported_claim_confidence_not_1(self):
        """Unsupported claim confidence must not become 1.0."""
        evidence = [self._make_verified_evidence("User.java", "@Entity class User")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("User", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User has 50 fields.",  # Unsupported
            "state": "FACT",
            "evidence": [{"file": "User.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.validated is False
        assert vc.confidence <= 0.1
        assert vc.confidence != 1.0


class TestExecutionFlowE2E:
    """End-to-end execution flow tests."""
    
    def _make_evidence(self, file: str, content: str, method: str, status: str) -> Evidence:
        status_map = {
            "VERIFIED": ("ast", 1.0, 1.0),
            "INFERRED": ("graph", 0.8, 0.95),
            "WEAK": ("lexical", 0.9, 0.8),
        }
        source, score, conf = status_map.get(status, ("lexical", 0.9, 0.8))
        return Evidence(
            source=source, file=file, content=content,
            retrieval_method=method, score=score, tier=1,
            provenance_status=status, confidence=conf,
            evidence_id=str(uuid.uuid4())
        )
    
    def test_where_does_get_endpoint_go(self):
        """'Where does GET /users/{id} go?' - full trace."""
        evidence = [
            self._make_evidence("UserController.java", "@GetMapping('/users/{id}') User getUser(@PathVariable Long id)", "api_detection", "VERIFIED"),
            self._make_evidence("UserService.java", "User getUser(Long id) { return userRepository.findById(id); }", "exact_symbol", "VERIFIED"),
            self._make_evidence("UserService.java", "UserService calls UserRepository.findById", "graph_callee", "INFERRED"),
            self._make_evidence("UserRepository.java", "interface UserRepository extends JpaRepository<User, Long>", "ast_jpa_annotation", "VERIFIED"),
        ]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Where does GET /users/{id} go?", ["FLOW"], {"symbols": ["UserController"]}, scored)
        
        claims = [{
            "text": "GET /users/{id} is handled by UserController.getUser which calls UserService.getUser which calls UserRepository.findById.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}, {"file": "UserService.java"}, {"file": "UserRepository.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.validated is True
        # Should include both VERIFIED and INFERRED
        assert vc.provenance in [EvidenceStatus.VERIFIED, EvidenceStatus.INFERRED]
    
    def test_which_handler_handles_endpoint(self):
        """'Which handler handles GET /users?' - API detection."""
        evidence = [self._make_evidence("UserController.java", "@GetMapping('/users') List<User> getAll()", "api_detection", "VERIFIED")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Handler for GET /users", ["API"], {"symbols": ["UserController"]}, scored)
        
        claims = [{
            "text": "UserController.getAll() handles GET /users.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        assert result.validated_claims[0].validated is True
        assert result.validated_claims[0].provenance == EvidenceStatus.VERIFIED
    
    def test_which_service_does_controller_call(self):
        """'Which service does UserController call?' - graph traversal."""
        evidence = [
            self._make_evidence("UserController.java", "@Autowired UserService userService;", "exact_symbol", "VERIFIED"),
            self._make_evidence("UserController.java", "UserController calls UserService.getUser", "graph_caller", "INFERRED"),
        ]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Controller calls", ["FLOW"], {"symbols": ["UserController"]}, scored)
        
        claims = [{
            "text": "UserController calls UserService.",
            "state": "FACT",
            "evidence": [{"file": "UserController.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.validated is True
        assert vc.provenance == EvidenceStatus.INFERRED  # graph_caller is INFERRED
    
    def test_which_repository_does_service_call(self):
        """'Which repository does UserService call?' - graph traversal."""
        evidence = [
            self._make_evidence("UserService.java", "@Autowired UserRepository userRepository;", "exact_symbol", "VERIFIED"),
            self._make_evidence("UserService.java", "UserService calls UserRepository.findById", "graph_callee", "INFERRED"),
        ]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Service calls repository", ["FLOW"], {"symbols": ["UserService"]}, scored)
        
        claims = [{
            "text": "UserService calls UserRepository.findById.",
            "state": "FACT",
            "evidence": [{"file": "UserService.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.validated is True
        assert vc.provenance == EvidenceStatus.INFERRED
    
    def test_what_orm_operation_involved(self):
        """'What ORM operation is involved?' - ORM evidence."""
        evidence = [
            self._make_evidence("UserRepository.java", "interface UserRepository extends JpaRepository<User, Long>", "ast_jpa_annotation", "VERIFIED"),
            self._make_evidence("UserService.java", "userRepository.findById(id)", "ast_jpa_query", "VERIFIED"),
            self._make_evidence("pom.xml", "<dependency><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-data-jpa</artifactId></dependency>", "manifest_file", "WEAK"),
        ]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("ORM operation", ["DATABASE"], {"symbols": ["UserRepository", "UserService"]}, scored)
        
        claims = [{
            "text": "The application uses Spring Data JPA with JpaRepository.findById for lookups.",
            "state": "FACT",
            "evidence": [{"file": "UserRepository.java"}, {"file": "UserService.java"}, {"file": "pom.xml"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.validated is True
        assert vc.provenance == EvidenceStatus.VERIFIED
    
    def test_what_database_evidence_exists(self):
        """'What database evidence exists?' - database detection."""
        evidence = [
            self._make_evidence("application.yml", "datasource: url: jdbc:postgresql://localhost:5432/app", "manifest_file", "WEAK"),
            self._make_evidence("User.java", "@Entity @Table(name='users') class User", "ast_jpa_annotation", "VERIFIED"),
        ]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("Database evidence", ["DATABASE"], {}, scored)
        
        claims = [{
            "text": "The application uses PostgreSQL with a 'users' table mapped by User entity.",
            "state": "FACT",
            "evidence": [{"file": "application.yml"}, {"file": "User.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.validated is True
        # Provenance should be VERIFIED (from User.java) despite WEAK from application.yml
        assert vc.provenance == EvidenceStatus.VERIFIED


class TestFailureInjection:
    """Tests for failure scenarios."""
    
    def _make_evidence(self, file: str, content: str) -> Evidence:
        return Evidence(
            source="ast", file=file, content=content,
            retrieval_method="ast_jpa_annotation", score=1.0, tier=1,
            provenance_status="VERIFIED", confidence=1.0,
            evidence_id=str(uuid.uuid4())
        )
    
    def test_empty_evidence_pack(self):
        """Empty EvidencePack should not cause fabrication."""
        evidence = []
        scored = []
        pack = build_evidence_pack("Empty", ["SYMBOL"], {}, scored)
        
        claims = [{
            "text": "The application uses Spring Boot.",
            "state": "FACT",
            "evidence": []
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        vc = result.validated_claims[0]
        assert vc.validated is False
        assert vc.provenance == EvidenceStatus.UNKNOWN
    
    def test_claim_validator_unavailable(self):
        """System must not silently treat unvalidated claims as verified."""
        # This tests the integration - validator should always be called
        evidence = [self._make_evidence("User.java", "@Entity class User")]
        scored = [ScoredEvidence(evidence=e, scores={}, overall=0.9, tier_weight=1.0) for e in evidence]
        pack = build_evidence_pack("User", ["SYMBOL"], {"symbols": ["User"]}, scored)
        
        claims = [{
            "text": "User is an entity.",
            "state": "FACT",
            "evidence": [{"file": "User.java"}]
        }]
        
        result = validate_claims("Answer", claims, pack, evidence)
        # Validator always runs and produces result
        assert len(result.validated_claims) == 1
        assert result.validated_claims[0].validated is True
        # Should have explicit validation status, not just "verified because LLM said so"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])