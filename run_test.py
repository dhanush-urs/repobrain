import sys
sys.path.append("apps/api")
import pytest
pytest.main(["-s", "apps/api/tests/test_adversarial_overview.py::test_adversarial_false_positives"])
