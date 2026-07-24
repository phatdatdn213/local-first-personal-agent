"""Strict, dependency-free validation for model-generated tool arguments."""

from __future__ import annotations

import json
import math
from copy import deepcopy
from typing import Any

MAX_ARGUMENT_BYTES = 64 * 1024
MAX_SCHEMA_BYTES = 128 * 1024
MAX_SCHEMA_DEPTH = 12
MAX_ARRAY_ITEMS = 100
MAX_OBJECT_PROPERTIES = 64
MAX_STRING_BYTES = 32 * 1024
_ALLOWED_SCHEMA_KEYS = {
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "enum",
    "const",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "minItems",
    "maxItems",
    "description",
    "default",
    "title",
    "examples",
    "format",
    "deprecated",
    "readOnly",
    "writeOnly",
}


class ToolSchemaError(ValueError):
    """A tool declared a schema outside the supported safe subset."""


class ToolArgumentValidationError(ValueError):
    """Model-generated arguments do not conform to the registered schema."""


def _json_size(value: Any, *, limit_name: str) -> int:
    try:
        raw = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (OverflowError, RecursionError, TypeError, UnicodeError, ValueError) as exc:
        raise ToolArgumentValidationError(f"{limit_name}: not_json") from exc
    return len(raw)


def _schema_error(rule: str) -> ToolSchemaError:
    return ToolSchemaError(f"unsupported_or_invalid_schema:{rule}")


def _argument_error(path: str, rule: str) -> ToolArgumentValidationError:
    return ToolArgumentValidationError(f"{path}:{rule}")


def _validate_schema_node(schema: Any, *, depth: int = 0) -> None:
    if depth > MAX_SCHEMA_DEPTH:
        raise _schema_error("max_depth")
    if not isinstance(schema, dict):
        raise _schema_error("node_type")
    unknown_keywords = set(schema) - _ALLOWED_SCHEMA_KEYS
    if unknown_keywords:
        raise _schema_error("keyword")
    if "$ref" in schema:
        raise _schema_error("ref")
    for unsupported in ("allOf", "anyOf", "oneOf", "not", "patternProperties"):
        if unsupported in schema:
            raise _schema_error(unsupported)

    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        if not schema_type or not all(
            isinstance(item, str) and item in _TYPE_VALIDATORS for item in schema_type
        ):
            raise _schema_error("type")
    elif schema_type is not None and schema_type not in _TYPE_VALIDATORS:
        raise _schema_error("type")

    if "enum" in schema:
        enum = schema["enum"]
        if not isinstance(enum, list) or not enum:
            raise _schema_error("enum")
        try:
            json.dumps(enum, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise _schema_error("enum_json") from exc
    if "const" in schema:
        try:
            json.dumps(schema["const"], allow_nan=False)
        except (OverflowError, RecursionError, TypeError, ValueError) as exc:
            raise _schema_error("const_json") from exc

    for keyword in ("minLength", "maxLength", "minItems", "maxItems"):
        if keyword in schema and (
            not isinstance(schema[keyword], int)
            or isinstance(schema[keyword], bool)
            or schema[keyword] < 0
        ):
            raise _schema_error(keyword)
    for lower, upper in (("minLength", "maxLength"), ("minItems", "maxItems")):
        if lower in schema and upper in schema and schema[lower] > schema[upper]:
            raise _schema_error(f"{lower}_{upper}")
    for keyword in ("minimum", "maximum"):
        value = schema.get(keyword)
        if keyword in schema:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
            ):
                raise _schema_error(keyword)
    if "minimum" in schema and "maximum" in schema and schema["minimum"] > schema["maximum"]:
        raise _schema_error("minimum_maximum")

    properties = schema.get("properties")
    if properties is not None:
        allowed_types = [schema_type] if isinstance(schema_type, str) else schema_type
        if not allowed_types or "object" not in allowed_types:
            raise _schema_error("properties_type")
        if not isinstance(properties, dict) or len(properties) > MAX_OBJECT_PROPERTIES:
            raise _schema_error("properties")
        for name, child in properties.items():
            if not isinstance(name, str) or not name:
                raise _schema_error("property_name")
            _validate_schema_node(child, depth=depth + 1)

    required = schema.get("required")
    if required is not None:
        if (
            not isinstance(required, list)
            or not all(isinstance(item, str) for item in required)
            or len(required) != len(set(required))
        ):
            raise _schema_error("required")
        if properties is None or any(item not in properties for item in required):
            raise _schema_error("required_property")

    additional = schema.get("additionalProperties")
    if additional not in (None, True, False):
        _validate_schema_node(additional, depth=depth + 1)

    items = schema.get("items")
    if items is not None:
        allowed_types = [schema_type] if isinstance(schema_type, str) else schema_type
        if not allowed_types or "array" not in allowed_types:
            raise _schema_error("items_type")
        _validate_schema_node(items, depth=depth + 1)


def validate_tool_schema(schema: dict[str, Any]) -> None:
    """Validate once when a tool is registered."""

    try:
        raw = json.dumps(
            schema,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (OverflowError, RecursionError, TypeError, UnicodeError, ValueError) as exc:
        raise ToolSchemaError("unsupported_or_invalid_schema:not_json") from exc
    if len(raw) > MAX_SCHEMA_BYTES:
        raise ToolSchemaError("unsupported_or_invalid_schema:max_bytes")
    _validate_schema_node(schema)
    if schema.get("type") != "object":
        raise _schema_error("root_object")


def _is_type(value: Any, expected: str) -> bool:
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
        )
    if expected == "string":
        return isinstance(value, str)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return False


_TYPE_VALIDATORS = {
    "null",
    "boolean",
    "integer",
    "number",
    "string",
    "array",
    "object",
}


def _validate_value(value: Any, schema: dict[str, Any], *, path: str, depth: int) -> None:
    if depth > MAX_SCHEMA_DEPTH:
        raise _argument_error(path, "max_depth")

    expected = schema.get("type")
    if expected is not None:
        expected_types = [expected] if isinstance(expected, str) else expected
        if not any(_is_type(value, item) for item in expected_types):
            raise _argument_error(path, "type")

    if "const" in schema and value != schema["const"]:
        raise _argument_error(path, "const")
    if "enum" in schema and value not in schema["enum"]:
        raise _argument_error(path, "enum")

    if isinstance(value, str):
        if len(value.encode("utf-8")) > MAX_STRING_BYTES:
            raise _argument_error(path, "max_bytes")
        if "minLength" in schema and len(value) < schema["minLength"]:
            raise _argument_error(path, "minLength")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise _argument_error(path, "maxLength")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(float(value)):
            raise _argument_error(path, "finite")
        if "minimum" in schema and value < schema["minimum"]:
            raise _argument_error(path, "minimum")
        if "maximum" in schema and value > schema["maximum"]:
            raise _argument_error(path, "maximum")

    if isinstance(value, list):
        max_items = min(int(schema.get("maxItems", MAX_ARRAY_ITEMS)), MAX_ARRAY_ITEMS)
        if len(value) > max_items:
            raise _argument_error(path, "maxItems")
        if "minItems" in schema and len(value) < schema["minItems"]:
            raise _argument_error(path, "minItems")
        item_schema = schema.get("items")
        if item_schema is None and value:
            raise _argument_error(path, "items")
        if item_schema is not None:
            for index, item in enumerate(value):
                _validate_value(
                    item,
                    item_schema,
                    path=f"{path}[{index}]",
                    depth=depth + 1,
                )

    if isinstance(value, dict):
        if len(value) > MAX_OBJECT_PROPERTIES:
            raise _argument_error(path, "max_properties")
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        for name in required:
            if name not in value:
                raise _argument_error(f"{path}.{name}", "required")

        additional = schema.get("additionalProperties", False)
        for name, item in value.items():
            child_schema = properties.get(name)
            if child_schema is not None:
                _validate_value(
                    item,
                    child_schema,
                    path=f"{path}.{name}",
                    depth=depth + 1,
                )
            elif additional is True:
                continue
            elif isinstance(additional, dict):
                _validate_value(
                    item,
                    additional,
                    path=f"{path}.*",
                    depth=depth + 1,
                )
            else:
                raise _argument_error(path, "additionalProperties")


def validate_tool_arguments(
    schema: dict[str, Any],
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Return a validated deep copy so policy and execution see identical data."""

    if not isinstance(arguments, dict):
        raise ToolArgumentValidationError("$:type")
    if _json_size(arguments, limit_name="arguments") > MAX_ARGUMENT_BYTES:
        raise ToolArgumentValidationError("$:max_bytes")
    try:
        copied = deepcopy(arguments)
        _validate_value(copied, schema, path="$", depth=0)
    except ToolArgumentValidationError:
        raise
    except (OverflowError, RecursionError, TypeError, UnicodeError, ValueError) as exc:
        raise ToolArgumentValidationError("$:invalid") from exc
    return copied
