"""Compatibility contract for the atomic DSMR subscriber."""

from typing import Final

DOMAIN = "dsmr_atomic"
CONF_DSMR_ENTRY = "dsmr_entry_id"

# Runtime compatibility is granted by source contract fingerprint, not by the
# version strings recorded here for maintainer review.
REVIEWED_DSMR_SENSOR_CONTRACTS: Final[dict[str, tuple[str, ...]]] = {
    "d6a1636d12dcdd35627fde13a12d5bf99e98f0e7f1cb7907c0dee18238973b9b": (
        "2026.12.0",
        "2026.12.1",
        "2026.12.2",
    ),
}
