"""Central configuration: the 6 spec hyperparameters plus paths and LLM settings.

Hyperparameters are env-overridable (HP_ prefix not needed; plain names) and can be
changed at runtime via `update_hyperparameters` (used by the Ops tab and the SRE agent).
"""
from __future__ import annotations

import threading
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent

TENANTS = {
    "hospital_a": "St. Meridian Health (fictional)",
    "hospital_b": "Lakeside Regional (fictional)",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # --- LLM (ChatAnthropic via OpenRouter's Anthropic-compatible endpoint) ---
    openrouter_api_key: str = ""
    anthropic_base_url: str = "https://openrouter.ai/api"
    llm_model: str = "anthropic/claude-sonnet-5.5"
    fallback_llm_model: str = "anthropic/claude-haiku-5.5"
    llm_effort: str = "low"  # reasoning effort: low|medium|high (reasoning is mandatory on this model)
    mock_llm: bool = False
    embed_threads: int | None = None  # ONNX intra-op threads per process (set ~cores/workers when running several workers)
    cache_mock_answers: bool = False  # load tests only: let MOCK_LLM answers enter the semantic cache so the hit path is measured
    redis_url: str = "redis://localhost:6399/0"
    mcp_mode: str = "stdio"  # stdio (real MCP servers) | inproc (direct calls; used for load tests)
    judge_sample_rate: float = 0.25  # share of live answers scored by the Sonnet faithfulness judge
    # --- SRE agent thresholds (not spec hyperparameters) ---
    sre_p95_ms: float = 0.0  # 0 = auto: 2500 ms (spec KPI) with MOCK_LLM, 20000 ms with the real mandatory-reasoning LLM
    sre_error_rate: float = 0.2
    sre_inflight_throttle: int = 24
    sre_inflight_open: int = 96
    sre_429_threshold: int = 3
    sre_breaker_cooldown_s: float = 15.0
    sre_interval_s: float = 2.0
    embed_model: str = "BAAI/bge-base-en-v1.5"

    # --- Hyperparameter 1: semantic chunk size / overlap (tokens) ---
    chunk_size: int = Field(500, ge=100, le=1000)
    chunk_overlap: int = Field(50, ge=0, le=200)
    # --- Hyperparameter 2: graph traversal hop radius (SRE may throttle to 1) ---
    max_hops: int = Field(2, ge=1, le=3)
    # --- Hyperparameter 3: subgraph pruning, top-K edges per seed entity ---
    top_k_edges: int = Field(15, ge=1, le=100)
    # --- Hyperparameter 4: hybrid RRF smoothing constant ---
    rrf_k: int = Field(60, ge=1, le=200)
    # --- Hyperparameter 5: temperatures ---
    synthesis_temperature: float = Field(0.0, ge=0.0, le=1.0)
    extraction_temperature: float = Field(0.1, ge=0.0, le=1.0)
    # --- Hyperparameter 6: semantic cache cosine threshold ---
    cache_threshold: float = Field(0.94, ge=0.5, le=1.0)

    # --- paths ---
    data_dir: Path = ROOT / "data"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def kuzu_dir(self) -> Path:
        return self.data_dir / "kuzu"

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"

    @property
    def snapshot_dir(self) -> Path:
        return self.data_dir / "snapshots"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def telemetry_dir(self) -> Path:
        return self.data_dir / "telemetry"


HYPERPARAMETERS = [
    "chunk_size", "chunk_overlap", "max_hops", "top_k_edges", "rrf_k",
    "synthesis_temperature", "extraction_temperature", "cache_threshold",
]

_lock = threading.Lock()
_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    with _lock:
        if _settings is None:
            _settings = Settings()
        return _settings


def update_hyperparameters(**changes) -> Settings:
    """Validate and apply runtime hyperparameter changes."""
    global _settings
    with _lock:
        current = (_settings or Settings()).model_dump()
        unknown = set(changes) - set(HYPERPARAMETERS)
        if unknown:
            raise ValueError(f"not hyperparameters: {sorted(unknown)}")
        current.update(changes)
        _settings = Settings.model_validate(current)  # re-validates ranges
        return _settings


def hyperparameters() -> dict:
    s = get_settings()
    return {k: getattr(s, k) for k in HYPERPARAMETERS}
