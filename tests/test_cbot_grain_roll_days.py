"""Regression: cbot_grain futures (ZC/ZW/ZS) roll_days = 25 (not 15).

Bug #4 surfaced 2026-04-28: TWS warned about ZC delivery exposure but the
bot did NOT auto-roll. Root cause: ZC-FUT registry entry had ``roll_days=15``.
With expiry=2026-05-14 (biz_day_before_15th rule), roll_date computed to
2026-04-29 — but IB liquidates physical-deliverable contracts ~5-7 days
BEFORE first notice day (~last biz day of the month prior to delivery,
i.e., 2026-04-30 for May contract). The bot still saw "1 day until roll"
when TWS already warned. User had to manually close ZC across CARVER/MAX/IB.

Fix: bump roll_days to 25 for ZC, ZW (cbot_grain) and ZS (cbot_soybean).
~25 days before expiry = ~10 days before first notice = ~5 days before TWS warns.
"""

from __future__ import annotations

from datetime import date

from src.core.futures_roll import should_roll
from src.core.symbol_registry import get


def test_zc_roll_days_is_25() -> None:
    e = get("ZC-FUT")
    assert e.roll_days == 25, (
        f"ZC-FUT roll_days must be 25 (was 15 — caused bug #4); got {e.roll_days}"
    )


def test_zw_roll_days_is_25() -> None:
    e = get("ZW-FUT")
    assert e.roll_days == 25


def test_zs_roll_days_is_25() -> None:
    e = get("ZS-FUT")
    assert e.roll_days == 25


def test_zc_should_roll_on_2026_04_28_for_may_contract() -> None:
    """Witness: roll_days=25 triggers roll on 2026-04-28. Pre-fix (roll_days=15)
    returned False on this date — that was the bug."""
    e = get("ZC-FUT")
    needs, next_month = should_roll(
        contract_month="202605",
        current_date=date(2026, 4, 28),
        roll_days=e.roll_days,
        expiry_rule=e.expiry_rule or "biz_day_before_15th",
        cycle=e.cycle or "cbot_grain",
    )
    assert needs is True, "ZC May 2026 contract MUST trigger roll on 2026-04-28 with roll_days=25"
    # cbot_grain cycle: H K N U Z (3, 5, 7, 9, 12). After May (5) -> July (7)
    assert next_month == "202607"


def test_zw_should_roll_on_2026_04_28_for_may_contract() -> None:
    e = get("ZW-FUT")
    needs, next_month = should_roll(
        contract_month="202605",
        current_date=date(2026, 4, 28),
        roll_days=e.roll_days,
        expiry_rule=e.expiry_rule or "biz_day_before_15th",
        cycle=e.cycle or "cbot_grain",
    )
    assert needs is True
    assert next_month == "202607"


def test_zc_does_not_roll_too_early_for_july_contract() -> None:
    """Sanity: a contract still ~3 months out should NOT trigger roll
    on 2026-04-28. Otherwise the bot over-rolls and wastes premium."""
    e = get("ZC-FUT")
    needs, _ = should_roll(
        contract_month="202607",
        current_date=date(2026, 4, 28),
        roll_days=e.roll_days,
        expiry_rule=e.expiry_rule or "biz_day_before_15th",
        cycle=e.cycle or "cbot_grain",
    )
    assert needs is False, (
        "July 2026 ZC contract has expiry ~2026-07-14; roll_date=~2026-06-19. "
        "Today 2026-04-28 must be BEFORE roll_date (no over-rolling)."
    )
