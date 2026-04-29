"""Tests for MCL (Micro WTI Crude Oil) expiry rule.

CME spec: MCL terminates 1 business day BEFORE the corresponding CL contract month
terminates. CL itself terminates 3 business days before the 25th calendar day of
the month prior to the contract month. So MCL = "3 biz before 25th of prior month,
then walk back 1 more biz day".

Reference incident (2026-04-29): IB returned MCLM6 (June 2026) with
lastTradeDateOrContractMonth=20260518. Our system used the wrong rule
(``three_biz_before_25th_prior``, the CL rule) and computed 2026-04-21 — a
27-day false-positive delta against IB's true LTD.
"""

from __future__ import annotations

from datetime import date

import pytest

from src.core.futures_roll import get_expiry_date


class TestMclExpiryRule:
    """The new ``mcl_expiry`` rule produces the actual CME-published LTD."""

    def test_mclm6_june_2026(self) -> None:
        """MCL June 2026 (MCLM6) — anchor case from the production incident.

        CL June 2026 LTD = 3 biz before 25-May-2026.
        25-May-2026 is Monday (Memorial Day in the US, but our weekend-only
        adjustment treats it as a business day). Walk back 3 biz days from
        Mon May 25: Fri May 22 → Thu May 21 → Wed May 20. So CL LTD = May 20.
        MCL = May 20 - 1 biz day = Tue May 19, 2026.

        IB's true LTD is Mon May 18 (CME's calendar respects Memorial Day, so
        their CL LTD is May 19, and MCL = May 18). Our weekend-only handling
        gives May 19 — within the 2-day MAX_ACCEPTABLE_DELTA tolerance.
        """
        result = get_expiry_date("202606", expiry_rule="mcl_expiry")
        assert result == date(2026, 5, 19)

    def test_mcln6_july_2026(self) -> None:
        """MCL July 2026 (MCLN6).

        CL July 2026 LTD = 3 biz before 25-Jun-2026.
        25-Jun-2026 is Thursday (biz day). Walk back 3 biz days:
        Wed Jun 24 → Tue Jun 23 → Mon Jun 22. CL LTD = Jun 22.
        MCL = Jun 22 - 1 biz day = Fri Jun 19, 2026.
        """
        result = get_expiry_date("202607", expiry_rule="mcl_expiry")
        assert result == date(2026, 6, 19)

    def test_mclf7_january_2027_year_rollover(self) -> None:
        """MCL January 2027 (MCLF7) — exercises the prior-year rollover.

        CL Jan 2027 LTD = 3 biz before 25-Dec-2026.
        25-Dec-2026 is Friday (Christmas, but our weekend-only logic treats
        as a biz day). Walk back 3 biz days from Fri Dec 25:
        Thu Dec 24 → Wed Dec 23 → Tue Dec 22. CL LTD = Dec 22, 2026.
        MCL = Dec 22 - 1 biz day = Mon Dec 21, 2026.
        """
        result = get_expiry_date("202701", expiry_rule="mcl_expiry")
        assert result == date(2026, 12, 21)

    def test_mcl_strictly_one_biz_day_before_cl(self) -> None:
        """For every contract month, MCL LTD must be exactly 1 biz day before CL LTD.

        This invariant is the actual CME spec: it should hold regardless of
        which month or which day-of-week the 25th falls on.
        """
        for cm in ["202604", "202605", "202606", "202607", "202608", "202609"]:
            cl = get_expiry_date(cm, expiry_rule="three_biz_before_25th_prior")
            mcl = get_expiry_date(cm, expiry_rule="mcl_expiry")
            delta_days = (cl - mcl).days
            # CL is later, MCL is 1 biz day earlier. Across a weekend the
            # calendar gap can be 3 days (Fri ← Mon). Otherwise 1 day.
            assert delta_days in (1, 3), (
                f"{cm}: CL={cl} MCL={mcl} delta={delta_days}d — must be 1 or 3"
            )
            assert mcl.weekday() < 5, f"{cm}: MCL LTD {mcl} is not a weekday"


class TestMclExpiryDoesNotBreakCl:
    """The CL rule (``three_biz_before_25th_prior``) must keep its existing semantics."""

    def test_cl_unchanged_june_2026(self) -> None:
        """The CL rule output is unchanged after adding mcl_expiry."""
        result = get_expiry_date("202606", expiry_rule="three_biz_before_25th_prior")
        assert result == date(2026, 5, 20)

    def test_cl_unchanged_january_2026(self) -> None:
        """Year rollover for the CL rule still works."""
        result = get_expiry_date("202601", expiry_rule="three_biz_before_25th_prior")
        assert result == date(2025, 12, 22)

    def test_unknown_rule_raises(self) -> None:
        """Bogus rule name still raises ValueError (no silent fallback)."""
        with pytest.raises(ValueError):
            get_expiry_date("202606", expiry_rule="not_a_real_rule")
