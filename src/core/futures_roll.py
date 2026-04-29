"""
Futures Roll Date Logic — Pure, No I/O.

Handles futures contract management for all registered contracts:
- Expiry date calculation (multiple rules per exchange convention)
- Next contract month determination (monthly or quarterly HMUZ cycle)
- Roll decision (should we roll N days before expiry?)
- Front month selection (which month to use for new entries)

Supported expiry rules:
    - "last_friday": Last Friday of month (MET crypto futures)
    - "third_friday": 3rd Friday of month (equity index: MES, MNQ, M2K, FESX)
    - "third_wednesday": 3rd Wednesday of month (VIX futures)
    - "last_business_day": Last weekday of month (generic fallback)
    - "third_last_biz_day": 3rd-to-last business day of month (COMEX: MGC, SIL)
    - "three_biz_before_25th_prior": 3 biz days before 25th of prior month (NYMEX crude: CL)
    - "mcl_expiry": 1 biz day before three_biz_before_25th_prior (NYMEX micro crude: MCL)
    - "three_biz_before_first": 3 biz days before 1st of contract month (NYMEX gas: NG)
    - "seventh_last_biz_day": 7th-to-last business day of month (CBOT: 10Y/ZN)

Contract month format: "YYYYMM" (e.g., "202603" = March 2026)
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta


def _validate_contract_month(contract_month: str) -> tuple[int, int]:
    """Validate and parse contract month string.

    Returns:
        Tuple of (year, month)

    Raises:
        ValueError: If format is invalid
    """
    if len(contract_month) != 6 or not contract_month.isdigit():
        raise ValueError(f"Invalid contract_month format: {contract_month!r} (expected YYYYMM)")

    year = int(contract_month[:4])
    month = int(contract_month[4:6])

    if month < 1 or month > 12:
        raise ValueError(f"Invalid month in contract_month: {contract_month!r}")

    return year, month


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """Get the Nth occurrence of a weekday in a month.

    Args:
        year: Year
        month: Month (1-12)
        weekday: 0=Monday, 4=Friday, etc.
        n: Which occurrence (1=first, 2=second, 3=third)

    Returns:
        The date of the Nth weekday in that month.
    """
    first_day = date(year, month, 1)
    # Days until the target weekday from the 1st
    days_ahead = (weekday - first_day.weekday()) % 7
    first_occurrence = first_day + timedelta(days=days_ahead)
    return first_occurrence + timedelta(weeks=n - 1)


def get_expiry_date(
    contract_month: str,
    expiry_rule: str = "last_friday",
) -> date:
    """Get the expiry date for a contract month using the specified rule.

    Supported rules:
        - "last_friday": Last Friday of month (MET crypto futures)
        - "third_friday": 3rd Friday of month (equity index: MES, MNQ, M2K, FESX)
        - "third_wednesday": 3rd Wednesday of month (VIX futures)
        - "last_business_day": Last weekday of month (generic fallback)
        - "third_last_biz_day": 3rd-to-last business day (COMEX: MGC, SIL)
        - "three_biz_before_25th_prior": 3 biz before 25th of prior month (NYMEX crude: CL)
        - "mcl_expiry": 1 biz day before three_biz_before_25th_prior (NYMEX micro crude: MCL)
        - "three_biz_before_first": 3 biz before 1st of contract month (NYMEX gas: NG)
        - "seventh_last_biz_day": 7th-to-last business day (CBOT: 10Y/ZN)

    Args:
        contract_month: "YYYYMM" format (e.g., "202603")
        expiry_rule: Expiry rule string

    Returns:
        The expiry date.

    Raises:
        ValueError: If contract_month format or expiry_rule is invalid.
    """
    year, month = _validate_contract_month(contract_month)

    if expiry_rule == "last_friday":
        _, last_day = calendar.monthrange(year, month)
        last_date = date(year, month, last_day)
        days_since_friday = (last_date.weekday() - 4) % 7
        return last_date - timedelta(days=days_since_friday)

    if expiry_rule == "third_friday":
        return _nth_weekday(year, month, 4, 3)  # weekday 4 = Friday

    if expiry_rule == "third_wednesday":
        return _nth_weekday(year, month, 2, 3)  # weekday 2 = Wednesday

    if expiry_rule == "last_business_day":
        _, last_day = calendar.monthrange(year, month)
        last_date = date(year, month, last_day)
        # Walk backward from last day to find a weekday (Mon-Fri)
        while last_date.weekday() >= 5:  # 5=Saturday, 6=Sunday
            last_date -= timedelta(days=1)
        return last_date

    if expiry_rule == "third_last_biz_day":
        # 3rd-to-last business day of contract month (COMEX: MGC, SIL)
        _, last_day = calendar.monthrange(year, month)
        d = date(year, month, last_day)
        biz_count = 0
        for _ in range(30):
            if d.weekday() < 5:
                biz_count += 1
                if biz_count == 3:
                    return d
            d -= timedelta(days=1)
        raise ValueError(
            f"third_last_biz_day: could not find 3rd-to-last business day "
            f"for {year}-{month:02d} within 30 iterations"
        )

    if expiry_rule == "three_biz_before_25th_prior":
        # 3 business days before the 25th of the month PRIOR to contract month
        # (NYMEX crude oil: CL)
        if month == 1:
            prior_year, prior_month = year - 1, 12
        else:
            prior_year, prior_month = year, month - 1
        target = date(prior_year, prior_month, 25)
        # If 25th falls on weekend, use the preceding business day
        while target.weekday() >= 5:
            target -= timedelta(days=1)
        # Walk back 3 business days from the (adjusted) 25th
        d = target
        count = 0
        while count < 3:
            d -= timedelta(days=1)
            if d.weekday() < 5:
                count += 1
        return d

    if expiry_rule == "mcl_expiry":
        # NYMEX Micro WTI Crude Oil (MCL): per CME spec, MCL terminates exactly
        # 1 business day BEFORE the corresponding-month CL contract terminates.
        # Recursively compute CL's date, then walk back 1 biz day.
        # Note: this implementation uses weekend-only "biz day" semantics, as
        # the rest of futures_roll does. US holidays (Memorial Day etc.) are
        # not currently honoured; expect ≤2-day deltas vs IB on holiday-
        # adjacent months, which stays inside MAX_ACCEPTABLE_DELTA_DAYS.
        cl_date = get_expiry_date(contract_month, expiry_rule="three_biz_before_25th_prior")
        d = cl_date - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        return d

    if expiry_rule == "three_biz_before_first":
        # 3 business days before the 1st of the contract month
        # (NYMEX natural gas: NG — this puts expiry in the prior month)
        first_of_month = date(year, month, 1)
        d = first_of_month
        count = 0
        while count < 3:
            d -= timedelta(days=1)
            if d.weekday() < 5:
                count += 1
        return d

    if expiry_rule == "biz_day_before_15th":
        # Business day before the 15th of the contract month
        # (CBOT grains: ZW/ZC/ZS — last trading day per CME rulebook)
        fifteenth = date(year, month, 15)
        d = fifteenth - timedelta(days=1)  # 14th
        while d.weekday() >= 5:  # Walk back past weekends
            d -= timedelta(days=1)
        return d

    if expiry_rule == "seventh_last_biz_day":
        # 7th-to-last business day of contract month (CBOT: 10Y/ZN T-Notes)
        _, last_day = calendar.monthrange(year, month)
        d = date(year, month, last_day)
        biz_count = 0
        for _ in range(30):
            if d.weekday() < 5:
                biz_count += 1
                if biz_count == 7:
                    return d
            d -= timedelta(days=1)
        raise ValueError(
            f"seventh_last_biz_day: could not find 7th-to-last business day "
            f"for {year}-{month:02d} within 30 iterations"
        )

    raise ValueError(f"Unknown expiry_rule: {expiry_rule!r}")


# Named delivery-month schedules for non-standard cycles.
_CYCLE_MONTHS: dict[str, list[int]] = {
    "cbot_grain": [3, 5, 7, 9, 12],  # ZC/ZW: H K N U Z
    "cbot_soybean": [1, 3, 5, 7, 8, 9, 11],  # ZS: F H K N Q U X
}


def get_next_contract_month(
    current_month: str,
    cycle: str = "monthly",
) -> str:
    """Get the next contract month based on cycle type.

    Args:
        current_month: "YYYYMM" format
        cycle: "monthly", "quarterly" (HMUZ), "bimonthly_even",
               "cbot_grain" (HKNUZ), or "cbot_soybean" (FHKNQUX)

    Returns:
        Next contract month in "YYYYMM" format.
    """
    year, month = _validate_contract_month(current_month)

    if cycle in _CYCLE_MONTHS:
        months = _CYCLE_MONTHS[cycle]
        # Find next delivery month strictly after current month
        for m in months:
            if m > month:
                month = m
                break
        else:
            # Wrap to first month of next year
            year += 1
            month = months[0]
    elif cycle == "monthly":
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1
    elif cycle == "quarterly":
        # Jump to next HMUZ month
        if month >= 12:
            year += 1
            month = 3
        elif month >= 9:
            month = 12
        elif month >= 6:
            month = 9
        elif month >= 3:
            month = 6
        else:
            month = 3
    elif cycle == "bimonthly_even":
        # Jump to next even month (Feb/Apr/Jun/Aug/Oct/Dec)
        if month >= 12:
            year += 1
            month = 2
        elif month >= 10:
            month = 12
        elif month >= 8:
            month = 10
        elif month >= 6:
            month = 8
        elif month >= 4:
            month = 6
        elif month >= 2:
            month = 4
        else:
            month = 2
    else:
        raise ValueError(f"Unknown cycle: {cycle!r}")

    return f"{year:04d}{month:02d}"


def should_roll(
    contract_month: str,
    current_date: date,
    roll_days: int = 5,
    expiry_rule: str = "last_friday",
    cycle: str = "monthly",
) -> tuple[bool, str]:
    """Check if a futures position should be rolled to the next contract.

    Roll when current_date >= (expiry - roll_days).

    Args:
        contract_month: Current position's contract month ("YYYYMM")
        current_date: Today's date
        roll_days: Days before expiry to trigger roll
        expiry_rule: Expiry rule for the contract
        cycle: Contract cycle ("monthly" or "quarterly")

    Returns:
        Tuple of (should_roll: bool, next_month: str).
        next_month is always populated for convenience.
    """
    expiry = get_expiry_date(contract_month, expiry_rule)
    roll_date = expiry - timedelta(days=roll_days)
    next_month = get_next_contract_month(contract_month, cycle)

    return current_date >= roll_date, next_month


def get_front_month(
    current_date: date,
    roll_days: int = 5,
    cycle: str = "monthly",
    expiry_rule: str = "last_friday",
) -> str:
    """Get the appropriate front month contract for new entries.

    If we're within roll_days of the current month's expiry,
    use the next contract instead.

    For quarterly contracts, finds the nearest HMUZ month first.
    For bimonthly_even contracts, finds the nearest even month first.

    Args:
        current_date: Today's date
        roll_days: Days before expiry to prefer next contract
        cycle: Contract cycle ("monthly", "quarterly", or "bimonthly_even")
        expiry_rule: Expiry rule for the contract

    Returns:
        Contract month in "YYYYMM" format.
    """
    year = current_date.year
    month = current_date.month

    if cycle in _CYCLE_MONTHS:
        # Named cycle: find nearest delivery month >= current month
        valid_months = _CYCLE_MONTHS[cycle]
        candidate_month = None
        candidate_year = year
        for vm in valid_months:
            if vm >= month:
                candidate_month = vm
                break
        if candidate_month is None:
            candidate_year = year + 1
            candidate_month = valid_months[0]
    elif cycle == "quarterly":
        # Find the nearest quarterly month >= current month
        quarterly_months = [3, 6, 9, 12]
        candidate_month = None
        candidate_year = year
        for qm in quarterly_months:
            if qm >= month:
                candidate_month = qm
                break
        if candidate_month is None:
            # Current month is past December's contract → next year March
            candidate_month = 3
            candidate_year = year + 1
    elif cycle == "bimonthly_even":
        # Find the nearest even month >= current month
        even_months = [2, 4, 6, 8, 10, 12]
        candidate_month = None
        candidate_year = year
        for em in even_months:
            if em >= month:
                candidate_month = em
                break
        if candidate_month is None:
            # Current month is past December → next year February
            candidate_month = 2
            candidate_year = year + 1
    else:
        candidate_month = month
        candidate_year = year

    candidate = f"{candidate_year:04d}{candidate_month:02d}"
    initial_candidate = candidate

    # Keep rolling forward until we find a contract whose expiry is far enough away.
    # NYMEX crude/gas contracts expire in the month BEFORE the contract month,
    # so consecutive contracts can both be expired simultaneously.
    for _ in range(12):  # Safety bound: max 12 rolls
        expiry = get_expiry_date(candidate, expiry_rule)
        if current_date >= expiry - timedelta(days=roll_days):
            candidate = get_next_contract_month(candidate, cycle)
        else:
            break
    else:
        raise ValueError(
            f"Could not find non-expired front month after 12 rolls from {initial_candidate}"
        )

    return candidate
