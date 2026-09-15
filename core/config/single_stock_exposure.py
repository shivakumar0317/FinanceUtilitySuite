"""
Enterprise RMS - Single Stock Exposure Configuration.

Business limits are kept outside the calculation service so they can be
changed without changing the exposure calculation logic.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SingleStockExposureConfig:
    """Configurable Single Scrip Exposure business rules."""

    # Client-level limits.
    client_level_exposure_limit: float = 15_000_000.0  # ₹1.50 Cr
    large_mid_cap_limit: float = 5_000_000.0  # ₹50 Lakh
    small_cap_limit: float = 2_500_000.0  # ₹25 Lakh

    # Member-level approved MTF and concentration percentages.
    mtf_approved_for_member: float = 420_000_000.0  # ₹42 Cr
    nifty_50_member_percent: float = 40.0
    nifty_next_100_member_percent: float = 30.0
    other_member_percent: float = 20.0

    def validate(self) -> None:
        """Validate business parameters."""
        positive = {
            "client_level_exposure_limit": self.client_level_exposure_limit,
            "large_mid_cap_limit": self.large_mid_cap_limit,
            "small_cap_limit": self.small_cap_limit,
            "mtf_approved_for_member": self.mtf_approved_for_member,
        }

        for name, value in positive.items():
            if value <= 0:
                raise ValueError(f"{name} must be greater than zero.")

        percentages = {
            "nifty_50_member_percent": self.nifty_50_member_percent,
            "nifty_next_100_member_percent": self.nifty_next_100_member_percent,
            "other_member_percent": self.other_member_percent,
        }

        for name, value in percentages.items():
            if not 0 < value <= 100:
                raise ValueError(f"{name} must be between 0 and 100.")
