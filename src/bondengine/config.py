"""Centralized environment configuration for the Bond Pricing Engine API."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ENGINE_VERSION = "1.0.0"

_REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    version: str
    samples_dir: Path
    benchmark_path: Path
    frontend_dist: Path
    max_batch_size: int
    max_elasticity_points: int
    max_body_bytes: int
    cors_origins: tuple[str, ...]
    invariant_seed: int


def load_settings() -> Settings:
    """Load configuration from environment variables with safe defaults."""
    raw_cors = os.getenv("BONDENGINE_CORS_ORIGINS", "").strip()
    cors_origins = tuple(
        origin.strip() for origin in raw_cors.split(",") if origin.strip()
    )

    return Settings(
        version=ENGINE_VERSION,
        samples_dir=Path(os.getenv("BONDENGINE_SAMPLES_DIR", str(_REPO_ROOT / "data" / "samples"))),
        benchmark_path=Path(
            os.getenv("BONDENGINE_BENCHMARK_PATH", str(_REPO_ROOT / "benchmarks" / "results.json"))
        ),
        frontend_dist=Path(
            os.getenv("BONDENGINE_FRONTEND_DIST", str(_REPO_ROOT / "frontend" / "dist"))
        ),
        max_batch_size=int(os.getenv("BONDENGINE_MAX_BATCH_SIZE", "100000")),
        max_elasticity_points=int(os.getenv("BONDENGINE_MAX_ELASTICITY_POINTS", "10000")),
        max_body_bytes=int(os.getenv("BONDENGINE_MAX_BODY_BYTES", str(100 * 1024 * 1024))),
        cors_origins=cors_origins,
        invariant_seed=int(os.getenv("BONDENGINE_INVARIANT_SEED", "42")),
    )
