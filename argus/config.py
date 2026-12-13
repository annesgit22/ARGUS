"""Central configuration for ARGUS.

All settings are read from environment variables (optionally via a .env file)
so that nothing secret is ever committed to the repository.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional convenience, not required
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - dotenv is optional
    pass


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATE_DIR = PROJECT_ROOT / ".argus"


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass
class ExplorationSettings:
    """Tunables for the deterministic exploration algorithms."""

    # Minimum number of distinct values sampled per column for overlap tests.
    # The sample grows with the table (distinct_sample_fraction of its rows)
    # up to distinct_sample_max. Parent columns larger than the maximum are
    # checked in the database rather than from a sample.
    distinct_sample_limit: int = field(
        default_factory=lambda: _env_int("ARGUS_DISTINCT_SAMPLE_LIMIT", 5000)
    )
    distinct_sample_fraction: float = field(
        default_factory=lambda: _env_float("ARGUS_DISTINCT_SAMPLE_FRACTION", 0.10)
    )
    distinct_sample_max: int = field(
        default_factory=lambda: _env_int("ARGUS_DISTINCT_SAMPLE_MAX", 50_000)
    )
    # In-database containment checks per child column, most promising parent
    # first. Bounds runtime on wide schemas.
    max_db_checks_per_column: int = field(
        default_factory=lambda: _env_int("ARGUS_MAX_DB_CHECKS_PER_COLUMN", 5)
    )
    # Number of example values kept for display / LLM context.
    example_value_count: int = field(
        default_factory=lambda: _env_int("ARGUS_EXAMPLE_VALUE_COUNT", 5)
    )
    # Minimum inclusion coefficient for an inferred foreign key to be recorded.
    min_inclusion: float = field(
        default_factory=lambda: _env_float("ARGUS_MIN_INCLUSION", 0.85)
    )
    # Minimum confidence for an inferred foreign key to be stored at all.
    min_fk_confidence: float = field(
        default_factory=lambda: _env_float("ARGUS_MIN_FK_CONFIDENCE", 0.55)
    )
    # A child column with fewer distinct values than this is treated as a flag
    # or enum rather than a foreign key reference.
    min_child_distinct: int = field(
        default_factory=lambda: _env_int("ARGUS_MIN_CHILD_DISTINCT", 2)
    )
    # Tables larger than this are profiled from a sample rather than in full.
    full_scan_row_limit: int = field(
        default_factory=lambda: _env_int("ARGUS_FULL_SCAN_ROW_LIMIT", 200_000)
    )

    # Infer foreign keys that reference a multi-column primary key or unique
    # constraint as a unit (takes(course_id, sec_id, semester, year) ->
    # section). Off by default: it recovers composite edges single-column
    # search cannot, but it also reports genuine-but-undeclared tuple
    # inclusions (formula_1's pitStops -> lapTimes), and it has not been
    # tuned on a held-out benchmark split. See README "Composite keys".
    composite_fks: bool = field(
        default_factory=lambda: os.getenv("ARGUS_COMPOSITE_FKS", "0").strip().lower()
        in ("1", "true", "yes", "on")
    )

    # --- Relationship scoring. The defaults are the calibrated values; change
    # them only against a held-out benchmark split, never the one you report.
    # Confidence = w_inclusion * inclusion * density factor
    #            + w_name * name similarity + w_uniqueness * parent uniqueness
    #            + w_type * type compatibility, then multiplied by penalties.
    weight_inclusion: float = field(
        default_factory=lambda: _env_float("ARGUS_WEIGHT_INCLUSION", 0.45)
    )
    weight_name: float = field(default_factory=lambda: _env_float("ARGUS_WEIGHT_NAME", 0.42))
    weight_uniqueness: float = field(
        default_factory=lambda: _env_float("ARGUS_WEIGHT_UNIQUENESS", 0.08)
    )
    weight_type: float = field(default_factory=lambda: _env_float("ARGUS_WEIGHT_TYPE", 0.05))
    # Coincidence discount: a parent whose integer values fill at least
    # dense_density of their range has its inclusion multiplied by
    # dense_factor; at least semidense_density, by semidense_factor.
    dense_density: float = field(default_factory=lambda: _env_float("ARGUS_DENSE_DENSITY", 0.85))
    dense_factor: float = field(default_factory=lambda: _env_float("ARGUS_DENSE_FACTOR", 0.5))
    semidense_density: float = field(
        default_factory=lambda: _env_float("ARGUS_SEMIDENSE_DENSITY", 0.5)
    )
    semidense_factor: float = field(
        default_factory=lambda: _env_float("ARGUS_SEMIDENSE_FACTOR", 0.75)
    )
    # Multipliers applied to the confidence of a candidate whose child is
    # its own table's surrogate key, whose child has under three distinct
    # values, that was measured from a sample, or that is a self-reference
    # with / without a hierarchy name (manager_id) backing it.
    penalty_surrogate_pk: float = field(
        default_factory=lambda: _env_float("ARGUS_PENALTY_SURROGATE_PK", 0.45)
    )
    penalty_tiny_domain: float = field(
        default_factory=lambda: _env_float("ARGUS_PENALTY_TINY_DOMAIN", 0.6)
    )
    penalty_sampled: float = field(
        default_factory=lambda: _env_float("ARGUS_PENALTY_SAMPLED", 0.95)
    )
    penalty_self_reference_named: float = field(
        default_factory=lambda: _env_float("ARGUS_PENALTY_SELF_REFERENCE_NAMED", 0.90)
    )
    penalty_self_reference: float = field(
        default_factory=lambda: _env_float("ARGUS_PENALTY_SELF_REFERENCE", 0.70)
    )


@dataclass
class LLMSettings:
    """DeepSeek V4 Flash, called through its OpenAI-compatible endpoint."""

    api_key: str = field(default_factory=lambda: os.getenv("DEEPSEEK_API_KEY", ""))
    base_url: str = field(
        default_factory=lambda: os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    )
    model: str = field(
        default_factory=lambda: os.getenv("ARGUS_LLM_MODEL", "deepseek-v4-flash")
    )
    temperature: float = field(
        default_factory=lambda: _env_float("ARGUS_LLM_TEMPERATURE", 0.0)
    )
    max_tokens: int = field(
        default_factory=lambda: _env_int("ARGUS_LLM_MAX_TOKENS", 2048)
    )
    timeout: float = field(default_factory=lambda: _env_float("ARGUS_LLM_TIMEOUT", 120.0))
    max_retries: int = field(default_factory=lambda: _env_int("ARGUS_LLM_MAX_RETRIES", 2))

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


@dataclass
class Settings:
    state_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv("ARGUS_STATE_DIR", str(DEFAULT_STATE_DIR))
        ).expanduser()
    )
    exploration: ExplorationSettings = field(default_factory=ExplorationSettings)
    llm: LLMSettings = field(default_factory=LLMSettings)

    # Hard cap on rows returned to the UI from a generated query.
    result_row_limit: int = field(
        default_factory=lambda: _env_int("ARGUS_RESULT_ROW_LIMIT", 200)
    )
    # Seconds before a generated query is abandoned.
    query_timeout: float = field(
        default_factory=lambda: _env_float("ARGUS_QUERY_TIMEOUT", 30.0)
    )
    # Maximum self-correction attempts after a failed execution.
    max_correction_attempts: int = field(
        default_factory=lambda: _env_int("ARGUS_MAX_CORRECTION_ATTEMPTS", 3)
    )
    # On PostgreSQL, LISTEN for the ARGUS event triggers' DDL notifications
    # instead of re-reading the catalog before every question. Falls back to
    # the per-question check whenever the triggers are missing or the
    # listening connection is down.
    live_drift: bool = field(
        default_factory=lambda: os.getenv("ARGUS_LIVE_DRIFT", "1").strip().lower()
        not in ("0", "false", "no", "off")
    )

    @property
    def memory_path(self) -> Path:
        return self.state_dir / "memory.sqlite"

    def ensure_dirs(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)


_settings: Settings | None = None


def get_settings(refresh: bool = False) -> Settings:
    """Return the process-wide settings singleton."""
    global _settings
    if _settings is None or refresh:
        _settings = Settings()
        _settings.ensure_dirs()
    return _settings
