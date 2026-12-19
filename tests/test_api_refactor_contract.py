"""Compare the public contract with the R0 pre-extraction snapshot."""

import json
from copy import deepcopy
from pathlib import Path

from src.interfaces.api import create_app
from tests.test_api import make_test_settings


def test_routes_methods_payloads_responses_and_schema_names_match_r0_with_additions(tmp_path):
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
    calendar_item = schemas["CalendarItemResponse"]
    calendar_item["properties"] = {
        "all_day": {"default": False, "title": "All Day", "type": "boolean"},
        "end_at": {
            "anyOf": [{"type": "string"}, {"type": "null"}],
            "title": "End At",
        },
        **calendar_item["properties"],
    }
    clear = deepcopy(schemas["SetDailyTargetAction"])
    clear["title"] = "ClearDailyTargetAction"
    clear["properties"]["action"]["const"] = "clear_daily_focus_target"
    del clear["properties"]["target_sessions"]
    clear["required"].remove("target_sessions")
    schemas["ClearDailyTargetAction"] = clear

    after = create_app(make_test_settings(tmp_path)).openapi()
    todo_request_ref = after["paths"]["/todos/proposals"]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]["$ref"]
    todo_request_schema = after["components"]["schemas"][todo_request_ref.rsplit("/", 1)[-1]]
    assert todo_request_schema["properties"].pop("daily") == {
        "anyOf": [{"type": "string", "enum": ["start", "stop"]}, {"type": "null"}],
        "title": "Daily",
    }
    assert todo_request_schema["properties"].pop("repeat_interval") == {
        "anyOf": [{"type": "string", "enum": ["daily", "weekly", "monthly"]}, {"type": "null"}],
        "title": "Repeat Interval",
    }
    assert todo_request_schema["properties"].pop("repeat_on") == {
        "anyOf": [{"type": "integer", "minimum": 1, "maximum": 31}, {"type": "null"}],
        "title": "Repeat On",
    }
    assert todo_request_schema["properties"].pop("repeat_rule_id") == {
        "anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}],
        "title": "Repeat Rule Id",
    }
    assert after["components"]["schemas"].pop("ProjectVaultReport")["required"] == [
        "title",
        "day",
        "group",
        "content",
    ]
    assert after["components"]["schemas"]["ProjectDetailResponse"]["properties"].pop(
        "vault_reports"
    ) == {
        "items": {"$ref": "#/components/schemas/ProjectVaultReport"},
        "type": "array",
        "title": "Vault Reports",
    }
    current_paths = after["paths"]
    workspace = current_paths.pop("/workspace-vaults")
    assert set(workspace) == {"get"}
    assert {parameter["name"] for parameter in workspace["get"]["parameters"]} == {
        "source",
        "note_id",
        "x-api-key",
    }
    reminder = current_paths.pop("/workspace-vaults/reminders")
    assert set(reminder) == {"post"}
    assert reminder["post"]["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/WorkspaceReminderRequest"
    }
    reminder_schema = after["components"]["schemas"].pop("WorkspaceReminderRequest")
    assert set(reminder_schema["required"]) == {"source", "key", "day", "time"}
    journey = current_paths.pop("/life-journey/work")
    assert set(journey) == {"get"}
    assert journey["get"]["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/JourneyWorkDay"
    }
    journey_day = after["components"]["schemas"].pop("JourneyWorkDay")
    journey_item = after["components"]["schemas"].pop("JourneyWorkItem")
    assert set(journey_day["required"]) == {"day", "items", "complete_snapshot"}
    assert set(journey_item["required"]) == {"key", "title", "kind", "ready", "required"}
    assert current_paths == paths
    assert after["components"] == expected["components"]
