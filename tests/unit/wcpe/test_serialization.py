from datetime import datetime, timezone
import unittest

from src.wcpe.constants import MODEL_VERSION
from src.wcpe.domain import (
    ContractScope,
    EventIdentity,
    MarketIdentity,
    OddsSnapshot,
    QuoteSnapshot,
)
from src.wcpe.serialization import to_json_safe, to_stable_json


SNAPSHOT_ID = "snapshot_0123456789abcdef0123456789abcdef"
PREDICTION_ID = "prediction_0123456789abcdef0123456789abcdef"
TRACE_ID = "trace_0123456789abcdef0123456789abcdef"


class SerializationTest(unittest.TestCase):
    def test_nested_dataclass_and_enum_serialization_is_json_safe(self) -> None:
        event = EventIdentity(
            event_id="event_world_cup_final",
            slug="world-cup-final",
            name="World Cup Final",
        )
        market = MarketIdentity(
            event=event,
            market_id="market_home_win_90m",
            title="Home team to win in 90 minutes",
            contract_scope=ContractScope.REGULATION_90M,
            outcome_name="Home",
            clob_token_id="123",
        )
        quote = QuoteSnapshot.from_clob_responses(
            snapshot_id=SNAPSHOT_ID,
            model_version=MODEL_VERSION,
            prediction_id=PREDICTION_ID,
            trace_id=TRACE_ID,
            market=market,
            clob_buy_response=0.42,
            clob_sell_response=0.46,
        )
        odds = OddsSnapshot.from_quote(quote)

        serialized = to_json_safe(odds)

        self.assertEqual(serialized["market"]["contract_scope"], "REGULATION_90M")
        self.assertEqual(serialized["quote"]["best_bid"], 0.42)
        self.assertEqual(serialized["executable_buy_price"], 0.46)
        self.assertIn("trace_id", serialized)

    def test_serialization_is_repeatable(self) -> None:
        value = {
            "scope": ContractScope.ADVANCE,
            "nested": {"b": 2, "a": 1},
        }

        serialized = [to_stable_json(value) for _ in range(100)]

        self.assertEqual(len(set(serialized)), 1)

    def test_unsupported_values_are_not_silently_dropped(self) -> None:
        with self.assertRaises(TypeError):
            to_json_safe(object())

    def test_datetime_is_not_silently_converted(self) -> None:
        value = datetime(2026, 7, 26, tzinfo=timezone.utc)

        with self.assertRaises(TypeError):
            to_json_safe(value)
        with self.assertRaises(TypeError):
            to_stable_json(value)


if __name__ == "__main__":
    unittest.main()
