"""WCPE Core MVP shared constants."""

NUMERIC_TOLERANCE = 1e-6
INITIAL_MAX_GOALS = 8
SCORE_MATRIX_MIN_MASS = 0.9995
MIN_LAMBDA = 0.05
MAX_LAMBDA = 5.0
MODEL_VERSION = "wcpe-core-mvp-0.1"

TRACE_FIELD_NAMES = (
    "snapshot_id",
    "model_version",
    "prediction_id",
    "trace_id",
)
