from .classify import Classification, classify
from .dedupe import CanonicalResult, build_canonical
from .normalize import Normalized, normalize, normalize_key

__all__ = [
    "CanonicalResult",
    "Classification",
    "Normalized",
    "build_canonical",
    "classify",
    "normalize",
    "normalize_key",
]
