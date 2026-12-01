"""Compare the public contract with the R0 pre-extraction snapshot."""

import json
from copy import deepcopy
from pathlib import Path

from src.interfaces.api import create_app
from tests.test_api import make_test_settings


def test_routes_methods_payloads_responses_and_schema_names_match_r0_with_focus_additions(tmp_path):
    expected = json.loads(
        (Path(__file__).parent / "fixtures/api-refactor-contract.json").read_text()
    )
    paths = expected["paths"]
    review = paths["/activity-history/review"]["get"]
    review["parameters"].insert(
        -1,
        {
            "name": "focus_session_id",
            "in": "query",
            "required": False,
            "schema": {
                "anyOf": [{"type": "string", "minLength": 1, "maxLength": 128}, {"type": "null"}],
                "title": "Focus Session Id",
            },
        },
    )
    action_body = paths["/activity-history/actions"]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    clear_ref = "#/components/schemas/ClearDailyTargetAction"
    action_body["oneOf"].append({"$ref": clear_ref})
    action_body["discriminator"]["mapping"]["clear_daily_focus_target"] = clear_ref

    schemas = expected["components"]["schemas"]
    clear = deepcopy(schemas["SetDailyTargetAction"])
    clear["title"] = "ClearDailyTargetAction"
    clear["properties"]["action"]["const"] = "clear_daily_focus_target"
    del clear["properties"]["target_sessions"]
    clear["required"].remove("target_sessions")
    schemas["ClearDailyTargetAction"] = clear

    after = create_app(make_test_settings(tmp_path)).openapi()
    assert after["paths"] == paths
    assert after["components"] == expected["components"]
