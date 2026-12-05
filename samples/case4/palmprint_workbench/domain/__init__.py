"""Pure domain package.

Submodules are imported explicitly so metadata-only tools can validate the
registry without importing OpenCV or other board image dependencies.
"""

from .runtime_catalog import candidate_readiness, resolve_runtime_model
from .candidates import CandidateManifest
from .registry import CandidateReadiness, CandidateSpec, ModelRegistry, ModelSpec

__all__ = [
    "CandidateReadiness",
    "CandidateManifest",
    "CandidateSpec",
    "ModelRegistry",
    "ModelSpec",
    "candidate_readiness",
    "resolve_runtime_model",
]
