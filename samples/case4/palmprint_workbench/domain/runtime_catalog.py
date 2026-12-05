"""Resolve a task-adapted teaching model after technical readiness checks."""

from __future__ import annotations

from .registry import CandidateReadiness, ModelRegistry, ModelSpec


def resolve_runtime_model(
    model_id: str,
    *,
    registry: ModelRegistry | None = None,
    verify_assets: bool = True,
) -> ModelSpec:
    """Resolve one task-adapted model after checking its files and board."""

    models = registry or ModelRegistry()
    try:
        spec = models.get_runtime(model_id)
    except KeyError as exc:
        readiness = models.candidate_readiness(model_id, verify_assets=verify_assets)
        if readiness.known:
            detail = "; ".join(readiness.reasons) or "task adapter or model file is unavailable"
            raise RuntimeError(f"Model {model_id!r} is not runnable: {detail}") from exc
        raise KeyError(f"Unknown teaching model: {model_id}") from exc

    # Keep the resolved spec instance so task-specific options survive
    # resolution; runtime readiness is checked independently of quality results.
    status = models.runtime_asset_status(spec)
    if not status.get("ok", False):
        raise RuntimeError(f"Model {model_id!r} assets are not ready: {status}")
    return models.runtime_spec_for_board(spec)


def candidate_readiness(
    candidate_id: str,
    *,
    registry: ModelRegistry | None = None,
    verify_assets: bool = True,
) -> CandidateReadiness:
    """Return structured technical readiness for a catalog candidate."""

    return (registry or ModelRegistry()).candidate_readiness(
        candidate_id,
        verify_assets=verify_assets,
    )


__all__ = ["CandidateReadiness", "candidate_readiness", "resolve_runtime_model"]
