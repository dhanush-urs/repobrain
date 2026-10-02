"""
Test to detect EvidenceSourceType drift between RepositoryBrain and Blueprint schemas.
"""
import pytest
from app.schemas.repository_brain import EvidenceSourceType as RBEvidenceSourceType
from app.schemas.blueprint import EvidenceSourceType as BPLEvidenceSourceType


def test_evidence_source_type_sync():
    """Ensure Blueprint EvidenceSourceType includes all RepositoryBrain values."""
    rb_values = set(e.value for e in RBEvidenceSourceType)
    bp_values = set(e.value for e in BPLEvidenceSourceType)

    # Blueprint must be a superset of RepositoryBrain
    missing = rb_values - bp_values
    assert not missing, f"Blueprint missing evidence source types: {missing}"

    # Report extra values in Blueprint (should be intentional additions)
    extra = bp_values - rb_values
    # These are expected additions in Blueprint
    expected_extra = {"database", "config_file", "config_analysis"}
    unexpected_extra = extra - expected_extra
    assert not unexpected_extra, f"Unexpected extra values in Blueprint: {unexpected_extra}"


def test_evidence_source_type_no_duplicates():
    """Ensure no duplicate values in either enum."""
    rb_values = [e.value for e in RBEvidenceSourceType]
    bp_values = [e.value for e in BPLEvidenceSourceType]

    assert len(rb_values) == len(set(rb_values)), "Duplicate values in RepositoryBrain EvidenceSourceType"
    assert len(bp_values) == len(set(bp_values)), "Duplicate values in Blueprint EvidenceSourceType"


if __name__ == "__main__":
    test_evidence_source_type_sync()
    test_evidence_source_type_no_duplicates()
    print("All sync tests passed!")