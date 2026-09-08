from __future__ import annotations

import unittest

from src.core.secretary_contract import (
    SECRETARY_TOOL_SPECS,
    SECRETARY_TOOLS,
    SecretaryContractError,
    SecretaryDataClass,
    SecretaryToolKind,
    secretary_can_approve,
    validate_secretary_call,
)


class SecretaryContractTests(unittest.TestCase):
    def test_exact_tool_inventory_has_no_wildcard_or_approval(self) -> None:
        self.assertEqual(len(SECRETARY_TOOL_SPECS), 11)
        self.assertEqual(len(SECRETARY_TOOLS), 11)
        self.assertEqual(
            {spec.kind for spec in SECRETARY_TOOL_SPECS},
            {SecretaryToolKind.READ, SecretaryToolKind.PROPOSAL},
        )
        for spec in SECRETARY_TOOL_SPECS:
            self.assertNotIn("*", spec.name)
            self.assertNotIn("*", spec.path_template)
            self.assertNotIn("approve", spec.name)
            self.assertFalse(secretary_can_approve(spec.name))

    def test_unknown_tool_and_extra_fields_fail_closed(self) -> None:
        with self.assertRaisesRegex(SecretaryContractError, "^secretary_tool_denied$"):
            validate_secretary_call("secretary_get_everything", {}, "personal")
        with self.assertRaisesRegex(SecretaryContractError, "^secretary_arguments_invalid$"):
            validate_secretary_call(
                "secretary_get_todos", {"limit": 10, "secret": "no"}, "personal"
            )

    def test_read_arguments_are_bounded_and_normalized(self) -> None:
        spec, arguments = validate_secretary_call(
            "secretary_search_memory",
            {"query": "  kế hoạch tuần  ", "limit": 10},
            SecretaryDataClass.LOCAL_ONLY,
        )
        self.assertEqual(spec.response_item_limit, 20)
        self.assertEqual(arguments, {"query": "kế hoạch tuần", "limit": 10})
        with self.assertRaisesRegex(SecretaryContractError, "^secretary_limit_invalid$"):
            validate_secretary_call(
                "secretary_search_memory", {"query": "x", "limit": 21}, "personal"
            )

    def test_proposal_requires_idempotency_identity(self) -> None:
        with self.assertRaisesRegex(SecretaryContractError, "^secretary_arguments_invalid$"):
            validate_secretary_call("secretary_stage_todo", {"title": "Việc mới"}, "personal")
        _, arguments = validate_secretary_call(
            "secretary_stage_todo",
            {"client_request_id": "a" * 32, "title": "  Việc mới  "},
            "personal",
        )
        self.assertEqual(arguments["title"], "Việc mới")

    def test_capture_is_text_only_and_company_data_stays_local(self) -> None:
        _, arguments = validate_secretary_call(
            "secretary_stage_capture",
            {"client_request_id": "b" * 32, "content": "ghi lại"},
            "company",
        )
        self.assertEqual(arguments["input_type"], "text")
        with self.assertRaisesRegex(SecretaryContractError, "^secretary_input_type_invalid$"):
            validate_secretary_call(
                "secretary_stage_capture",
                {
                    "client_request_id": "b" * 32,
                    "content": "ghi lại",
                    "input_type": "file",
                },
                "company",
            )

    def test_all_four_declared_data_classes_are_explicitly_supported(self) -> None:
        for data_class in ("company", "personal", "public", "local_only"):
            spec, _arguments = validate_secretary_call("secretary_get_todos", {}, data_class)
            self.assertIn(SecretaryDataClass(data_class), spec.allowed_data_classes)
        with self.assertRaisesRegex(SecretaryContractError, "^secretary_data_class_invalid$"):
            validate_secretary_call("secretary_get_todos", {}, "secret")

    def test_identifiers_and_tags_are_strict(self) -> None:
        _, arguments = validate_secretary_call(
            "secretary_stage_work_result",
            {"client_request_id": "c" * 32, "execution_id": "d" * 32},
            "local_only",
        )
        self.assertEqual(arguments["execution_id"], "d" * 32)
        with self.assertRaisesRegex(SecretaryContractError, "^secretary_tags_invalid$"):
            validate_secretary_call(
                "secretary_stage_note",
                {
                    "client_request_id": "e" * 32,
                    "title": "Ghi chú",
                    "content": "Nội dung",
                    "tags": ["trùng", "trùng"],
                },
                "personal",
            )


if __name__ == "__main__":
    unittest.main()
