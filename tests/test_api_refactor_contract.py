"""Compare the public contract with the R0 pre-extraction snapshot."""

import json
from pathlib import Path

from src.interfaces.api import create_app
from tests.test_api import make_test_settings


def test_routes_methods_payloads_responses_and_schema_names_match_r0(tmp_path):
    before = json.loads((Path(__file__).parent / "fixtures/api-refactor-contract.json").read_text())
    after = create_app(make_test_settings(tmp_path)).openapi()
    assert after["paths"] == before["paths"]
    assert after["components"] == before["components"]
