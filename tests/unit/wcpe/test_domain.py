from dataclasses import fields
import math
import unittest

from src.wcpe.constants import MODEL_VERSION
from src.wcpe.domain import (
    ContractScope,
    DecisionEligibility,
    EventIdentity,
    ExecutableMarketState,
    GameModelInput,
    GameModelState,
    MarketIdentity,
    Modifier,
    OddsSnapshot,
    QuoteSnapshot,
    ReasonCode,
    Severity,
    validate_probability_price,
)


SNAPSHOT_ID = "snapshot_0123456789abcdef0123456789abcdef"
PREDICTION_ID = "prediction_0123456789abcdef0123456789abcdef"
TRACE_ID = "trace_0123456789abcdef0123456789abcdef"


def sample_event() -> EventIdentity:
    return EventIdentity(
        event_id="event_world_cup_final",
        slug="world-cup-final",
        name="World Cup Final",
    )


def sample_market(scope: ContractScope = ContractScope.REGULATION_90M) -> MarketIdentity:
    return MarketIdentity(
        event=sample_event(),
        market_id="market_home_win_90m",
        title="Home team to win in 90 minutes",
        contract_scope=scope,
        outcome_name="Home",
        clob_token_id="123",
    )


def sample_quote() -> QuoteSnapshot:
    return QuoteSnapshot.from_clob_responses(
        snapshot_id=SNAPSHOT_ID,
        model_version=MODEL_VERSION,
        prediction_id=PREDICTION_ID,
        trace_id=TRACE_ID,
        market=sample_market(),
        clob_buy_response=0.42,
        clob_sell_response=0.46,
    )


class DomainTest(unittest.TestCase):
    def test_contract_scope_rejects_undefined_values(self) -> None:
        with self.assertRaises(ValueError):
            ContractScope("REGULATION")

        with self.assertRaises(ValueError):
            sample_market(scope="REGULATION")

    def test_probability_prices_are_strictly_inside_zero_and_one(self) -> None:
        for invalid in (0, 1, -0.01, 1.01):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    validate_probability_price(invalid)
                with self.assertRaises(ValueError):
                    QuoteSnapshot.from_clob_responses(
                        snapshot_id=SNAPSHOT_ID,
                        model_version=MODEL_VERSION,
                        prediction_id=PREDICTION_ID,
                        trace_id=TRACE_ID,
                        market=sample_market(),
                        clob_buy_response=invalid,
                        clob_sell_response=0.5,
                    )

    def test_non_finite_probability_prices_are_rejected(self) -> None:
        for invalid in (math.nan, math.inf, -math.inf):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    validate_probability_price(invalid)
                with self.assertRaises(ValueError):
                    QuoteSnapshot.from_clob_responses(
                        snapshot_id=SNAPSHOT_ID,
                        model_version=MODEL_VERSION,
                        prediction_id=PREDICTION_ID,
                        trace_id=TRACE_ID,
                        market=sample_market(),
                        clob_buy_response=invalid,
                        clob_sell_response=0.5,
                    )
                with self.assertRaises(ValueError):
                    QuoteSnapshot.from_clob_responses(
                        snapshot_id=SNAPSHOT_ID,
                        model_version=MODEL_VERSION,
                        prediction_id=PREDICTION_ID,
                        trace_id=TRACE_ID,
                        market=sample_market(),
                        clob_buy_response=0.5,
                        clob_sell_response=invalid,
                    )

    def test_clob_response_semantics_are_explicit(self) -> None:
        quote = sample_quote()
        odds = OddsSnapshot.from_quote(quote)

        self.assertEqual(quote.best_bid, 0.42)
        self.assertEqual(quote.best_ask, 0.46)
        self.assertEqual(odds.executable_buy_price, 0.46)
        self.assertEqual(odds.executable_sell_price, 0.42)
        self.assertAlmostEqual(odds.spread, 0.04)

    def test_crossed_quote_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            QuoteSnapshot.from_clob_responses(
                snapshot_id=SNAPSHOT_ID,
                model_version=MODEL_VERSION,
                prediction_id=PREDICTION_ID,
                trace_id=TRACE_ID,
                market=sample_market(),
                clob_buy_response=0.51,
                clob_sell_response=0.5,
            )

    def test_locked_quote_allows_zero_spread(self) -> None:
        quote = QuoteSnapshot.from_clob_responses(
            snapshot_id=SNAPSHOT_ID,
            model_version=MODEL_VERSION,
            prediction_id=PREDICTION_ID,
            trace_id=TRACE_ID,
            market=sample_market(),
            clob_buy_response=0.5,
            clob_sell_response=0.5,
        )

        self.assertEqual(quote.executable_buy_price, 0.5)
        self.assertEqual(quote.executable_sell_price, 0.5)
        self.assertEqual(quote.spread, 0)

    def test_formal_state_objects_contain_trace_fields(self) -> None:
        required = {"snapshot_id", "model_version", "prediction_id", "trace_id"}
        for cls in (
            QuoteSnapshot,
            OddsSnapshot,
            ExecutableMarketState,
            GameModelInput,
            GameModelState,
        ):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(required.issubset({item.name for item in fields(cls)}))

    def test_trace_fields_reject_empty_string_and_none(self) -> None:
        base_kwargs = {
            "snapshot_id": SNAPSHOT_ID,
            "model_version": MODEL_VERSION,
            "prediction_id": PREDICTION_ID,
            "trace_id": TRACE_ID,
            "market": sample_market(),
            "best_bid": 0.42,
            "best_ask": 0.46,
        }

        for field_name in ("snapshot_id", "model_version", "prediction_id", "trace_id"):
            for invalid in ("", None):
                with self.subTest(field_name=field_name, invalid=invalid):
                    kwargs = {**base_kwargs, field_name: invalid}
                    with self.assertRaises(ValueError):
                        QuoteSnapshot(**kwargs)

    def test_blocking_severity_requires_blocked_eligibility(self) -> None:
        with self.assertRaises(ValueError):
            ExecutableMarketState(
                snapshot_id=SNAPSHOT_ID,
                model_version=MODEL_VERSION,
                prediction_id=PREDICTION_ID,
                trace_id=TRACE_ID,
                market=sample_market(),
                decision_eligibility=DecisionEligibility.ELIGIBLE,
                severity=Severity.BLOCKING,
                reason_codes=(ReasonCode.MR_CONSISTENCY_BLOCK,),
            )

    def test_game_model_error_band_order_is_validated(self) -> None:
        model_input = GameModelInput(
            snapshot_id=SNAPSHOT_ID,
            model_version=MODEL_VERSION,
            prediction_id=PREDICTION_ID,
            trace_id=TRACE_ID,
            event=sample_event(),
        )

        with self.assertRaises(ValueError):
            GameModelState(
                snapshot_id=SNAPSHOT_ID,
                model_version=MODEL_VERSION,
                prediction_id=PREDICTION_ID,
                trace_id=TRACE_ID,
                model_input=model_input,
                decision_eligibility=DecisionEligibility.ELIGIBLE,
                severity=Severity.INFO,
                error_band=(0.4, 0.3, 0.5),
            )

    def test_modifier_requires_formal_fields(self) -> None:
        modifier = Modifier(
            modifier_id="mod_lineup_home_1",
            feature_id="lineup",
            target="home_lambda",
            delta=0.1,
            uncertainty=0.02,
            source_id="source_1",
            timestamp="2026-07-26T00:00:00Z",
            status="ACTIVE",
            deduplication_key="lineup:home:starter-a",
        )

        self.assertEqual(modifier.deduplication_key, "lineup:home:starter-a")

        with self.assertRaises(ValueError):
            Modifier(
                modifier_id="mod_missing_delta",
                feature_id="lineup",
                target="home_lambda",
                delta=None,
                uncertainty=0.02,
                source_id="source_1",
                timestamp="2026-07-26T00:00:00Z",
                status="ACTIVE",
                deduplication_key="lineup:home:starter-a",
            )


if __name__ == "__main__":
    unittest.main()
