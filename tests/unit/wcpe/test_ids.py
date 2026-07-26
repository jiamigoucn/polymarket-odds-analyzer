import unittest

from src.wcpe.ids import (
    canonical_json,
    make_prediction_id,
    make_snapshot_id,
    make_trace_id,
    validate_prediction_id,
    validate_snapshot_id,
    validate_trace_id,
)


class IdsTest(unittest.TestCase):
    def test_same_canonical_input_generates_same_ids(self) -> None:
        left = {"event": "world-cup-final", "markets": ["a", "b"]}
        right = {"markets": ["a", "b"], "event": "world-cup-final"}

        self.assertEqual(canonical_json(left), canonical_json(right))
        self.assertEqual(make_snapshot_id(left), make_snapshot_id(right))
        self.assertEqual(make_prediction_id(left), make_prediction_id(right))
        self.assertEqual(make_trace_id(left), make_trace_id(right))

    def test_different_core_input_generates_different_ids(self) -> None:
        first = {"event": "world-cup-final", "markets": ["a", "b"]}
        second = {"event": "world-cup-final", "markets": ["a", "c"]}

        self.assertNotEqual(make_snapshot_id(first), make_snapshot_id(second))
        self.assertNotEqual(make_prediction_id(first), make_prediction_id(second))
        self.assertNotEqual(make_trace_id(first), make_trace_id(second))

    def test_generated_ids_validate(self) -> None:
        payload = {"snapshot": "example"}

        snapshot_id = make_snapshot_id(payload)
        prediction_id = make_prediction_id(payload)
        trace_id = make_trace_id(payload)

        self.assertEqual(validate_snapshot_id(snapshot_id), snapshot_id)
        self.assertEqual(validate_prediction_id(prediction_id), prediction_id)
        self.assertEqual(validate_trace_id(trace_id), trace_id)

    def test_validation_rejects_wrong_prefix(self) -> None:
        with self.assertRaises(ValueError):
            validate_snapshot_id(make_prediction_id({"x": 1}))


if __name__ == "__main__":
    unittest.main()
