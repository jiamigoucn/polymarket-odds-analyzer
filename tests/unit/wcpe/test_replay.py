from __future__ import annotations

from copy import deepcopy
import json
import math
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from src.wcpe.domain import (
    DecisionEligibility,
    ExecutableMarketState,
    GameModelInput,
    OddsSnapshot,
    ReasonCode,
    Severity,
)
from src.wcpe.replay import (
    ReplayErrorCode,
    ReplayEventRecord,
    ReplayFixtureError,
    ReplayMarketRecord,
    ReplayModifierRecord,
    ReplayResult,
    ReplaySourceMetadata,
    load_fixture,
    replay_fixture,
    validate_fixture,
)
from src.wcpe.serialization import to_json_safe, to_stable_json


FIXTURE_PATH = Path("tests/fixtures/replay/example.json")


def example_fixture() -> dict[str, object]:
    return deepcopy(dict(load_fixture(FIXTURE_PATH)))


def set_nested(data: dict[str, object], path: tuple[object, ...], value: object) -> dict[str, object]:
    clone = deepcopy(data)
    current: object = clone
    for part in path[:-1]:
        current = current[part]  # type: ignore[index]
    current[path[-1]] = value  # type: ignore[index]
    return clone


def remove_nested(data: dict[str, object], path: tuple[object, ...]) -> dict[str, object]:
    clone = deepcopy(data)
    current: object = clone
    for part in path[:-1]:
        current = current[part]  # type: ignore[index]
    del current[path[-1]]  # type: ignore[index]
    return clone


def assert_replay_error(
    test_case: unittest.TestCase,
    data: dict[str, object],
    code: ReplayErrorCode,
    field_path: str,
    message_contains: str | None = None,
) -> None:
    with test_case.assertRaises(ReplayFixtureError) as context:
        replay_fixture(data)
    test_case.assertEqual(context.exception.code, code)
    test_case.assertEqual(context.exception.field_path, field_path)
    if message_contains is not None:
        test_case.assertIn(message_contains, context.exception.message)


class ReplayTest(unittest.TestCase):
    def test_legal_fixture_loads_and_replays_successfully(self) -> None:
        data = load_fixture(FIXTURE_PATH)
        result = replay_fixture(data)

        self.assertIsInstance(result, ReplayResult)
        self.assertEqual(result.fixture_version, "wcpe-replay-fixture-0.1")
        self.assertEqual(result.event.event.slug, "world-cup-final")
        self.assertEqual(len(result.markets), 2)
        self.assertEqual(len(result.quote_snapshots), 2)
        self.assertEqual(len(result.modifiers), 2)

    def test_same_fixture_replays_identically(self) -> None:
        data = example_fixture()

        first = to_stable_json(replay_fixture(data))
        second = to_stable_json(replay_fixture(data))

        self.assertEqual(first, second)

    def test_json_key_order_does_not_change_result(self) -> None:
        data = example_fixture()
        reordered = dict(reversed(list(data.items())))

        self.assertEqual(to_stable_json(replay_fixture(data)), to_stable_json(replay_fixture(reordered)))

    def test_array_order_does_not_change_result(self) -> None:
        data = example_fixture()
        reordered = deepcopy(data)
        reordered["markets"] = list(reversed(reordered["markets"]))  # type: ignore[index]
        reordered["quotes"] = list(reversed(reordered["quotes"]))  # type: ignore[index]
        reordered["modifiers"] = list(reversed(reordered["modifiers"]))  # type: ignore[index]

        self.assertEqual(to_stable_json(replay_fixture(data)), to_stable_json(replay_fixture(reordered)))

    def test_null_bid_and_ask_are_legal(self) -> None:
        data = set_nested(example_fixture(), ("quotes", 0, "best_bid"), None)
        data = set_nested(data, ("quotes", 0, "best_ask"), None)

        result = replay_fixture(data)

        self.assertIsNone(result.quote_snapshots[0].best_bid)
        self.assertIsNone(result.quote_snapshots[0].best_ask)

    def test_one_sided_quote_is_legal(self) -> None:
        data = set_nested(example_fixture(), ("quotes", 0, "best_bid"), None)

        result = replay_fixture(data)

        self.assertIsNone(result.quote_snapshots[0].best_bid)
        self.assertEqual(result.quote_snapshots[0].best_ask, 0.46)

    def test_crossed_quote_fails(self) -> None:
        data = set_nested(example_fixture(), ("quotes", 0, "best_bid"), 0.5)
        data = set_nested(data, ("quotes", 0, "best_ask"), 0.49)

        assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, "quotes[0]")

    def test_locked_quote_is_allowed(self) -> None:
        data = set_nested(example_fixture(), ("quotes", 0, "best_bid"), 0.5)
        data = set_nested(data, ("quotes", 0, "best_ask"), 0.5)

        result = replay_fixture(data)

        self.assertEqual(result.quote_snapshots[0].best_bid, 0.5)
        self.assertEqual(result.quote_snapshots[0].best_ask, 0.5)

    def test_bool_price_fails(self) -> None:
        cases = (
            (("quotes", 0, "best_bid"), True, "quotes[0].best_bid"),
            (("quotes", 0, "best_ask"), False, "quotes[0].best_ask"),
        )

        for path, value, field_path in cases:
            with self.subTest(field_path=field_path):
                data = set_nested(example_fixture(), path, value)
                assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, field_path)

    def test_non_finite_price_fails(self) -> None:
        for value in (math.nan, math.inf, -math.inf):
            with self.subTest(value=value):
                data = set_nested(example_fixture(), ("quotes", 0, "best_bid"), value)
                assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, "quotes[0].best_bid")

    def test_each_market_must_have_exactly_one_quote(self) -> None:
        data = example_fixture()
        data["quotes"] = data["quotes"][:1]  # type: ignore[index]

        assert_replay_error(
            self,
            data,
            ReplayErrorCode.REFERENCE_MISSING,
            "quotes[market_total_25_90m]",
        )

    def test_duplicate_quote_market_id_fails(self) -> None:
        data = example_fixture()
        quotes = deepcopy(data["quotes"])  # type: ignore[arg-type]
        quotes[1]["market_id"] = quotes[0]["market_id"]
        data["quotes"] = quotes

        assert_replay_error(self, data, ReplayErrorCode.DUPLICATE_IDENTIFIER, "quotes[1].market_id")

    def test_quote_referencing_missing_market_fails(self) -> None:
        data = set_nested(example_fixture(), ("quotes", 0, "market_id"), "missing_market")

        assert_replay_error(self, data, ReplayErrorCode.REFERENCE_MISSING, "quotes[0].market_id")

    def test_duplicate_market_id_fails(self) -> None:
        data = set_nested(example_fixture(), ("markets", 1, "market_id"), "market_home_win_90m")

        assert_replay_error(self, data, ReplayErrorCode.DUPLICATE_IDENTIFIER, "markets[1].market_id")

    def test_duplicate_detection_is_stable_before_sorting(self) -> None:
        first = set_nested(example_fixture(), ("markets", 1, "market_id"), "market_home_win_90m")
        second = deepcopy(first)
        second["markets"] = list(reversed(second["markets"]))  # type: ignore[index]

        errors = []
        for data in (first, second):
            with self.assertRaises(ReplayFixtureError) as context:
                replay_fixture(data)
            errors.append(context.exception)

        self.assertEqual([error.code for error in errors], [ReplayErrorCode.DUPLICATE_IDENTIFIER] * 2)
        self.assertIn("market_home_win_90m", errors[0].message)
        self.assertIn("market_home_win_90m", errors[1].message)

    def test_duplicate_non_null_clob_token_id_fails(self) -> None:
        data = set_nested(example_fixture(), ("markets", 1, "clob_token_id"), "token_home_win_90m")

        assert_replay_error(self, data, ReplayErrorCode.DUPLICATE_IDENTIFIER, "markets[1].clob_token_id")

    def test_duplicate_modifier_id_fails(self) -> None:
        data = set_nested(example_fixture(), ("modifiers", 1, "modifier_id"), "mod_lineup_home_1")

        assert_replay_error(self, data, ReplayErrorCode.DUPLICATE_IDENTIFIER, "modifiers[1].modifier_id")

    def test_duplicate_deduplication_key_is_allowed_and_preserved(self) -> None:
        result = replay_fixture(example_fixture())

        keys = [record.modifier.deduplication_key for record in result.modifiers]

        self.assertEqual(keys.count("lineup:home:starter-a"), 2)

    def test_modifier_time_order_is_validated(self) -> None:
        data = set_nested(example_fixture(), ("modifiers", 0, "observed_at"), "2026-07-25T21:00:00Z")

        assert_replay_error(self, data, ReplayErrorCode.TIME_BOUNDARY_VIOLATION, "modifiers[0].observed_at")

    def test_negative_uncertainty_fails_with_precise_field_path(self) -> None:
        data = set_nested(example_fixture(), ("modifiers", 0, "uncertainty"), -0.01)

        assert_replay_error(
            self,
            data,
            ReplayErrorCode.FIXTURE_SCHEMA_INVALID,
            "modifiers[0].uncertainty",
            "non-negative",
        )

    def test_observed_at_equal_to_snapshot_at_is_allowed(self) -> None:
        data = set_nested(example_fixture(), ("event", "observed_at"), "2026-07-26T00:00:00Z")
        data = set_nested(data, ("markets", 0, "observed_at"), "2026-07-26T00:00:00Z")
        data = set_nested(data, ("quotes", 0, "observed_at"), "2026-07-26T00:00:00Z")

        result = replay_fixture(data)

        self.assertEqual(result.event.observed_at, "2026-07-26T00:00:00Z")

    def test_observed_at_after_snapshot_at_fails(self) -> None:
        data = set_nested(example_fixture(), ("quotes", 0, "observed_at"), "2026-07-26T00:00:01Z")

        assert_replay_error(self, data, ReplayErrorCode.TIME_BOUNDARY_VIOLATION, "quotes[0].observed_at")

    def test_available_at_equal_to_snapshot_at_is_allowed(self) -> None:
        data = set_nested(example_fixture(), ("modifiers", 0, "available_at"), "2026-07-26T00:00:00Z")

        result = replay_fixture(data)

        self.assertEqual(result.modifiers[0].available_at, "2026-07-26T00:00:00Z")

    def test_available_at_after_snapshot_at_fails(self) -> None:
        data = set_nested(example_fixture(), ("modifiers", 0, "available_at"), "2026-07-26T00:00:01Z")

        assert_replay_error(self, data, ReplayErrorCode.TIME_BOUNDARY_VIOLATION, "modifiers[0].available_at")

    def test_missing_required_fields_fail_at_each_layer(self) -> None:
        cases = (
            (remove_nested(example_fixture(), ("snapshot_id",)), "fixture.snapshot_id"),
            (remove_nested(example_fixture(), ("event", "event_id")), "event.event_id"),
            (remove_nested(example_fixture(), ("markets", 0, "market_id")), "markets[0].market_id"),
            (remove_nested(example_fixture(), ("quotes", 0, "best_bid")), "quotes[0].best_bid"),
            (remove_nested(example_fixture(), ("modifiers", 0, "modifier_id")), "modifiers[0].modifier_id"),
            (
                remove_nested(example_fixture(), ("source_metadata", "source_id")),
                "source_metadata.source_id",
            ),
        )

        for data, field_path in cases:
            with self.subTest(field_path=field_path):
                assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, field_path)

    def test_empty_required_text_fails(self) -> None:
        cases = (
            ("", "event.name"),
            ("   ", "event.name"),
        )

        for value, field_path in cases:
            with self.subTest(value=value):
                data = set_nested(example_fixture(), ("event", "name"), value)
                assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, field_path)

    def test_invalid_contract_scope_fails(self) -> None:
        data = set_nested(example_fixture(), ("markets", 0, "contract_scope"), "REGULATION")

        assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, "markets[0].contract_scope")

    def test_invalid_line_fails(self) -> None:
        for value in ("2.5", math.nan, math.inf):
            with self.subTest(value=value):
                data = set_nested(example_fixture(), ("markets", 0, "line"), value)
                assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, "markets[0].line")

    def test_invalid_time_format_fails(self) -> None:
        data = set_nested(example_fixture(), ("snapshot_at",), "2026-07-26T00:00:00.000Z")

        assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, "snapshot_at")

    def test_non_utc_time_fails(self) -> None:
        data = set_nested(example_fixture(), ("snapshot_at",), "2026-07-26T00:00:00+00:00")

        assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, "snapshot_at")

    def test_unknown_fixture_version_fails(self) -> None:
        data = set_nested(example_fixture(), ("fixture_version",), "wcpe-replay-fixture-9.9")

        assert_replay_error(self, data, ReplayErrorCode.FIXTURE_VERSION_UNSUPPORTED, "fixture_version")

    def test_unknown_fields_fail_at_each_layer(self) -> None:
        cases = (
            (set_nested(example_fixture(), ("unexpected",), True), "fixture.unexpected"),
            (set_nested(example_fixture(), ("event", "unexpected"), True), "event.unexpected"),
            (set_nested(example_fixture(), ("markets", 0, "unexpected"), True), "markets[0].unexpected"),
            (set_nested(example_fixture(), ("quotes", 0, "unexpected"), True), "quotes[0].unexpected"),
            (set_nested(example_fixture(), ("modifiers", 0, "unexpected"), True), "modifiers[0].unexpected"),
            (
                set_nested(example_fixture(), ("source_metadata", "unexpected"), True),
                "source_metadata.unexpected",
            ),
        )

        for data, field_path in cases:
            with self.subTest(field_path=field_path):
                assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, field_path)

    def test_notes_wrong_type_fails(self) -> None:
        for value in ([], {}, 42):
            with self.subTest(value=value):
                data = set_nested(example_fixture(), ("source_metadata", "notes"), value)
                assert_replay_error(
                    self,
                    data,
                    ReplayErrorCode.FIXTURE_SCHEMA_INVALID,
                    "source_metadata.notes",
                )

    def test_top_level_id_format_is_validated(self) -> None:
        cases = (
            (set_nested(example_fixture(), ("snapshot_id",), "bad"), "snapshot_id"),
            (set_nested(example_fixture(), ("prediction_id",), "bad"), "prediction_id"),
            (set_nested(example_fixture(), ("trace_id",), "bad"), "trace_id"),
        )

        for data, field_path in cases:
            with self.subTest(field_path=field_path):
                assert_replay_error(self, data, ReplayErrorCode.FIXTURE_SCHEMA_INVALID, field_path)

    def test_source_defaults_to_fixture(self) -> None:
        data = remove_nested(example_fixture(), ("quotes", 0, "source"))

        result = replay_fixture(data)

        self.assertEqual(result.quote_snapshots[0].source, "fixture")

    def test_top_level_non_object_json_fails(self) -> None:
        with patch.object(Path, "read_text", return_value="[]"):
            with self.assertRaises(ReplayFixtureError) as context:
                load_fixture(Path("ignored.json"))

        self.assertEqual(context.exception.code, ReplayErrorCode.FIXTURE_SCHEMA_INVALID)
        self.assertEqual(context.exception.field_path, "fixture")

    def test_malformed_json_fails_with_replay_error(self) -> None:
        with patch.object(Path, "read_text", return_value="{"):
            with self.assertRaises(ReplayFixtureError) as context:
                load_fixture(Path("ignored.json"))

        self.assertEqual(context.exception.code, ReplayErrorCode.FIXTURE_SCHEMA_INVALID)
        self.assertEqual(context.exception.field_path, "fixture")
        self.assertIsInstance(context.exception.__cause__, json.JSONDecodeError)

    def test_non_utf8_fixture_fails_with_replay_error(self) -> None:
        decode_error = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

        with patch.object(Path, "read_text", side_effect=decode_error):
            with self.assertRaises(ReplayFixtureError) as context:
                load_fixture(Path("ignored.json"))

        self.assertEqual(context.exception.code, ReplayErrorCode.FIXTURE_SCHEMA_INVALID)
        self.assertEqual(context.exception.field_path, "fixture")
        self.assertIn("UTF-8", context.exception.message)
        self.assertIs(context.exception.__cause__, decode_error)

    def test_replay_result_does_not_contain_downstream_state_types(self) -> None:
        field_types = set(ReplayResult.__annotations__.values())

        self.assertNotIn(OddsSnapshot, field_types)
        self.assertNotIn(ExecutableMarketState, field_types)
        self.assertNotIn(GameModelInput, field_types)

    def test_replay_does_not_produce_eligibility_judgment(self) -> None:
        serialized = to_stable_json(replay_fixture(example_fixture()))

        for forbidden in (
            DecisionEligibility.ELIGIBLE.value,
            DecisionEligibility.BLOCKED.value,
            Severity.INFO.value,
            Severity.WARNING.value,
            Severity.BLOCKING.value,
            ReasonCode.OK.value,
        ):
            self.assertNotIn(forbidden, serialized)

    def test_event_record_preserves_observed_at(self) -> None:
        result = replay_fixture(example_fixture())

        self.assertIsInstance(result.event, ReplayEventRecord)
        self.assertEqual(result.event.observed_at, "2026-07-25T22:00:00Z")

    def test_market_record_preserves_observed_at(self) -> None:
        result = replay_fixture(example_fixture())

        self.assertIsInstance(result.markets[0], ReplayMarketRecord)
        self.assertEqual(result.markets[0].observed_at, "2026-07-25T22:05:00Z")

    def test_modifier_record_preserves_observed_at_and_available_at(self) -> None:
        result = replay_fixture(example_fixture())

        self.assertIsInstance(result.modifiers[0], ReplayModifierRecord)
        self.assertEqual(result.modifiers[0].observed_at, "2026-07-25T21:45:00Z")
        self.assertEqual(result.modifiers[0].available_at, "2026-07-25T22:00:00Z")

    def test_source_metadata_does_not_reference_original_dict(self) -> None:
        data = example_fixture()
        original_metadata = data["source_metadata"]
        result = replay_fixture(data)

        self.assertIsInstance(result.source_metadata, ReplaySourceMetadata)
        self.assertIsNot(result.source_metadata, original_metadata)

    def test_mutating_input_after_replay_does_not_change_result(self) -> None:
        data = example_fixture()
        result = replay_fixture(data)
        before = to_stable_json(result)

        data["snapshot_at"] = "2026-01-01T00:00:00Z"
        data["event"]["name"] = "Mutated"  # type: ignore[index]
        data["markets"][0]["title"] = "Mutated"  # type: ignore[index]
        data["source_metadata"]["source_id"] = "mutated"  # type: ignore[index]

        self.assertEqual(to_stable_json(result), before)

    def test_replay_fixture_does_not_mutate_input_fixture(self) -> None:
        data = example_fixture()
        before = deepcopy(data)

        replay_fixture(data)

        self.assertEqual(data, before)

    def test_output_collections_are_tuples(self) -> None:
        result = replay_fixture(example_fixture())

        self.assertIsInstance(result.markets, tuple)
        self.assertIsInstance(result.quote_snapshots, tuple)
        self.assertIsInstance(result.modifiers, tuple)

    def test_stable_serialization_preserves_all_replay_time_fields(self) -> None:
        serialized = to_stable_json(replay_fixture(example_fixture()))

        for expected in (
            "2026-07-26T00:00:00Z",
            "2026-07-25T22:00:00Z",
            "2026-07-25T22:05:00Z",
            "2026-07-25T22:10:00Z",
            "2026-07-25T21:30:00Z",
            "2026-07-25T21:45:00Z",
            "2026-07-25T22:00:00Z",
            "2026-07-27T00:00:00Z",
        ):
            self.assertIn(expected, serialized)

    def test_replay_fixture_error_exposes_fields(self) -> None:
        error = ReplayFixtureError(
            ReplayErrorCode.FIXTURE_SCHEMA_INVALID,
            "markets[0].market_id",
            "missing required field",
        )

        self.assertEqual(error.code, ReplayErrorCode.FIXTURE_SCHEMA_INVALID)
        self.assertEqual(error.field_path, "markets[0].market_id")
        self.assertEqual(error.message, "missing required field")

    def test_replay_fixture_error_string_contains_context(self) -> None:
        error = ReplayFixtureError(
            ReplayErrorCode.FIXTURE_SCHEMA_INVALID,
            "markets[0].market_id",
            "missing required field",
        )

        self.assertIn("FIXTURE_SCHEMA_INVALID", str(error))
        self.assertIn("markets[0].market_id", str(error))
        self.assertIn("missing required field", str(error))

    def test_fixture_file_is_not_modified_by_load_or_replay(self) -> None:
        before = FIXTURE_PATH.read_text(encoding="utf-8")

        data = load_fixture(FIXTURE_PATH)
        replay_fixture(data)
        replay_fixture(FIXTURE_PATH)

        self.assertEqual(FIXTURE_PATH.read_text(encoding="utf-8"), before)

    def test_replay_performs_no_network_access(self) -> None:
        with patch.object(socket, "socket", side_effect=AssertionError("network forbidden")):
            replay_fixture(example_fixture())

    def test_replay_performs_no_file_writes_for_mapping_input(self) -> None:
        with patch.object(Path, "write_text", side_effect=AssertionError("write forbidden")):
            with patch.object(Path, "write_bytes", side_effect=AssertionError("write forbidden")):
                replay_fixture(example_fixture())


if __name__ == "__main__":
    unittest.main()
