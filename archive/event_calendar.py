"""
Event Calendar for Economic Event Tracking.

Features:
- Economic event management
- Event impact assessment
- Market hours tracking
- Holiday schedules
- Event filtering
- Trading blackout periods
- Event notifications
"""

import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class EventType(Enum):
    """Types of economic events."""

    EARNINGS = "earnings"
    ECONOMIC_DATA = "economic_data"
    FED_MEETING = "fed_meeting"
    CENTRAL_BANK = "central_bank"
    GDP = "gdp"
    EMPLOYMENT = "employment"
    INFLATION = "inflation"
    RETAIL_SALES = "retail_sales"
    MANUFACTURING = "manufacturing"
    HOUSING = "housing"
    TRADE = "trade"
    CORPORATE = "corporate"
    IPO = "ipo"
    DIVIDEND = "dividend"
    SPLIT = "split"
    HOLIDAY = "holiday"
    MARKET_CLOSE = "market_close"
    OTHER = "other"


class EventImpact(Enum):
    """Impact level of events."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class EconomicEvent:
    """Represents an economic or market event."""

    event_id: str
    name: str
    event_type: EventType
    impact: EventImpact
    timestamp: datetime
    symbols: list[str] = field(default_factory=list)  # Affected symbols
    country: str = "US"
    actual: float | None = None
    forecast: float | None = None
    previous: float | None = None
    description: str | None = None
    source: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def _now(self) -> datetime:
        """Get current time, timezone-aware if self.timestamp is aware."""
        if self.timestamp.tzinfo is not None:
            return datetime.now(UTC)
        return datetime.now(tz=UTC)

    def is_upcoming(self) -> bool:
        """Check if event is upcoming."""
        return self.timestamp > self._now()

    def time_until(self) -> timedelta:
        """Get time until event."""
        return self.timestamp - self._now()

    def hours_until(self) -> float:
        """Get hours until event."""
        return self.time_until().total_seconds() / 3600

    def surprise(self) -> float | None:
        """Calculate surprise (actual vs forecast)."""
        if self.actual is not None and self.forecast is not None:
            if self.forecast != 0:
                return (self.actual - self.forecast) / abs(self.forecast)
            return self.actual - self.forecast
        return None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "event_id": self.event_id,
            "name": self.name,
            "event_type": self.event_type.value,
            "impact": self.impact.value,
            "timestamp": self.timestamp.isoformat(),
            "symbols": self.symbols,
            "country": self.country,
            "actual": self.actual,
            "forecast": self.forecast,
            "previous": self.previous,
            "description": self.description,
            "is_upcoming": self.is_upcoming(),
            "hours_until": round(self.hours_until(), 2) if self.is_upcoming() else None,
        }


@dataclass
class EventFilter:
    """Filter for events."""

    event_types: list[EventType] | None = None
    impacts: list[EventImpact] | None = None
    symbols: list[str] | None = None
    countries: list[str] | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None
    upcoming_only: bool = False


@dataclass
class MarketSchedule:
    """Market trading schedule."""

    market: str
    timezone: str
    regular_open: time
    regular_close: time
    pre_market_open: time | None = None
    after_hours_close: time | None = None
    weekend_closed: bool = True
    holidays: list[datetime] = field(default_factory=list)

    def is_open(self, dt: datetime | None = None) -> bool:
        """Check if market is open."""
        dt = dt or datetime.now(tz=UTC)

        # Check weekend
        if self.weekend_closed and dt.weekday() >= 5:
            return False

        # Check holidays
        if any(h.date() == dt.date() for h in self.holidays):
            return False

        # Check hours (handle overnight sessions where open > close)
        current_time = dt.time()
        if self.regular_open > self.regular_close:
            return current_time >= self.regular_open or current_time < self.regular_close
        return self.regular_open <= current_time < self.regular_close

    def is_pre_market(self, dt: datetime | None = None) -> bool:
        """Check if in pre-market hours."""
        if self.pre_market_open is None:
            return False

        dt = dt or datetime.now(tz=UTC)
        current_time = dt.time()

        return self.pre_market_open <= current_time < self.regular_open

    def is_after_hours(self, dt: datetime | None = None) -> bool:
        """Check if in after-hours trading."""
        if self.after_hours_close is None:
            return False

        dt = dt or datetime.now(tz=UTC)
        current_time = dt.time()

        return self.regular_close < current_time <= self.after_hours_close

    def next_open(self, dt: datetime | None = None) -> datetime:
        """Get next market open time."""
        dt = dt or datetime.now(tz=UTC)
        next_dt = dt.replace(hour=self.regular_open.hour, minute=self.regular_open.minute, second=0)

        # If already past open today, go to next day
        if dt.time() >= self.regular_open:
            next_dt += timedelta(days=1)

        # Skip weekends
        while next_dt.weekday() >= 5:
            next_dt += timedelta(days=1)

        # Skip holidays
        while any(h.date() == next_dt.date() for h in self.holidays):
            next_dt += timedelta(days=1)

        return next_dt

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "market": self.market,
            "timezone": self.timezone,
            "regular_open": self.regular_open.isoformat(),
            "regular_close": self.regular_close.isoformat(),
            "weekend_closed": self.weekend_closed,
            "num_holidays": len(self.holidays),
        }


@dataclass
class CalendarConfig:
    """Calendar configuration."""

    default_market: str = "NYSE"
    blackout_hours_before_high_impact: float = 0.5  # 30 minutes
    blackout_hours_after_high_impact: float = 0.25  # 15 minutes
    alert_hours_before: float = 1.0  # Alert 1 hour before
    include_low_impact: bool = True


class EventCalendar:
    """
    Economic event calendar.

    Tracks economic events, market schedules, and trading restrictions.
    """

    def __init__(
        self,
        config: CalendarConfig | None = None,
    ):
        """
        Initialize the calendar.

        Args:
            config: Calendar configuration
        """
        self._config = config or CalendarConfig()
        self._events: dict[str, EconomicEvent] = {}
        self._market_schedules: dict[str, MarketSchedule] = {}
        self._callbacks: list[Callable[[str, dict[str, Any]], None]] = []
        self._event_counter = 0

        # Initialize default market schedules
        self._init_default_schedules()

    def _init_default_schedules(self) -> None:
        """Initialize default market schedules."""
        self._market_schedules["NYSE"] = MarketSchedule(
            market="NYSE",
            timezone="America/New_York",
            regular_open=time(9, 30),
            regular_close=time(16, 0),
            pre_market_open=time(4, 0),
            after_hours_close=time(20, 0),
        )

        self._market_schedules["NASDAQ"] = MarketSchedule(
            market="NASDAQ",
            timezone="America/New_York",
            regular_open=time(9, 30),
            regular_close=time(16, 0),
            pre_market_open=time(4, 0),
            after_hours_close=time(20, 0),
        )

        self._market_schedules["LSE"] = MarketSchedule(
            market="LSE",
            timezone="Europe/London",
            regular_open=time(8, 0),
            regular_close=time(16, 30),
        )

        self._market_schedules["TSE"] = MarketSchedule(
            market="TSE",
            timezone="Asia/Tokyo",
            regular_open=time(9, 0),
            regular_close=time(15, 0),
        )

    def add_callback(self, callback: Callable[[str, dict[str, Any]], None]) -> None:
        """Add callback for calendar events."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable[[str, dict[str, Any]], None]) -> None:
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self, event: str, data: dict[str, Any]) -> None:
        """Notify callbacks."""
        for callback in self._callbacks:
            try:
                callback(event, data)
            except Exception:
                logger.debug("Callback error in event_calendar", exc_info=True)

    def add_event(
        self,
        name: str,
        event_type: EventType,
        impact: EventImpact,
        timestamp: datetime,
        symbols: list[str] | None = None,
        country: str = "US",
        forecast: float | None = None,
        previous: float | None = None,
        description: str | None = None,
    ) -> EconomicEvent:
        """
        Add an economic event.

        Args:
            name: Event name
            event_type: Type of event
            impact: Impact level
            timestamp: Event timestamp
            symbols: Affected symbols
            country: Country code
            forecast: Forecasted value
            previous: Previous value
            description: Event description

        Returns:
            Created EconomicEvent
        """
        self._event_counter += 1
        event_id = f"evt_{self._event_counter}"

        event = EconomicEvent(
            event_id=event_id,
            name=name,
            event_type=event_type,
            impact=impact,
            timestamp=timestamp,
            symbols=symbols or [],
            country=country,
            forecast=forecast,
            previous=previous,
            description=description,
        )

        self._events[event_id] = event

        self._notify_callbacks("event_added", event.to_dict())

        return event

    def update_event_actual(self, event_id: str, actual: float) -> None:
        """Update event with actual value."""
        if event_id in self._events:
            self._events[event_id].actual = actual
            self._notify_callbacks("event_updated", self._events[event_id].to_dict())

    def remove_event(self, event_id: str) -> None:
        """Remove an event."""
        self._events.pop(event_id, None)

    def get_event(self, event_id: str) -> EconomicEvent | None:
        """Get event by ID."""
        return self._events.get(event_id)

    def get_events(
        self,
        event_filter: EventFilter | None = None,
    ) -> list[EconomicEvent]:
        """
        Get events matching filter.

        Args:
            event_filter: Event filter

        Returns:
            List of matching events
        """
        events = list(self._events.values())

        if event_filter is None:
            return sorted(events, key=lambda e: e.timestamp)

        # Apply filters
        if event_filter.event_types:
            events = [e for e in events if e.event_type in event_filter.event_types]

        if event_filter.impacts:
            events = [e for e in events if e.impact in event_filter.impacts]

        if event_filter.symbols:
            events = [e for e in events if any(s in e.symbols for s in event_filter.symbols)]

        if event_filter.countries:
            events = [e for e in events if e.country in event_filter.countries]

        if event_filter.start_date:
            events = [e for e in events if e.timestamp >= event_filter.start_date]

        if event_filter.end_date:
            events = [e for e in events if e.timestamp <= event_filter.end_date]

        if event_filter.upcoming_only:
            events = [e for e in events if e.is_upcoming()]

        return sorted(events, key=lambda e: e.timestamp)

    def get_upcoming_events(
        self,
        hours: float = 24,
        impacts: list[EventImpact] | None = None,
    ) -> list[EconomicEvent]:
        """
        Get upcoming events within time window.

        Args:
            hours: Hours to look ahead
            impacts: Filter by impact levels

        Returns:
            List of upcoming events
        """
        now = datetime.now(tz=UTC)
        end = now + timedelta(hours=hours)

        event_filter = EventFilter(
            start_date=now,
            end_date=end,
            impacts=impacts,
            upcoming_only=True,
        )

        return self.get_events(event_filter)

    def get_events_for_symbol(
        self,
        symbol: str,
        hours: float = 24,
    ) -> list[EconomicEvent]:
        """Get events affecting a specific symbol."""
        event_filter = EventFilter(
            symbols=[symbol],
            start_date=datetime.now(tz=UTC),
            end_date=datetime.now(tz=UTC) + timedelta(hours=hours),
        )

        return self.get_events(event_filter)

    def get_high_impact_events(
        self,
        hours: float = 24,
    ) -> list[EconomicEvent]:
        """Get high impact events."""
        return self.get_upcoming_events(
            hours=hours,
            impacts=[EventImpact.HIGH, EventImpact.CRITICAL],
        )

    def is_blackout_period(
        self,
        symbol: str | None = None,
        timestamp: datetime | None = None,
    ) -> tuple[bool, EconomicEvent | None]:
        """
        Check if we're in a trading blackout period.

        NOTE: The ``timestamp`` parameter is accepted but not fully propagated
        to inner calls (get_high_impact_events uses datetime.now(tz=UTC) internally).
        For forward-looking checks, use get_upcoming_events() directly.

        Args:
            symbol: Check for specific symbol
            timestamp: Check for specific time

        Returns:
            (is_blackout, causing_event)
        """
        timestamp = timestamp or datetime.now(tz=UTC)

        # Get high impact events
        events = self.get_high_impact_events(hours=2)

        if symbol:
            events = [e for e in events if not e.symbols or symbol in e.symbols]

        for event in events:
            hours_until = event.hours_until()

            # Before event
            if 0 < hours_until <= self._config.blackout_hours_before_high_impact:
                return True, event

            # After event
            if -self._config.blackout_hours_after_high_impact <= hours_until <= 0:
                return True, event

        return False, None

    def should_reduce_exposure(
        self,
        symbol: str | None = None,
        hours_ahead: float = 1.0,
    ) -> tuple[bool, list[EconomicEvent]]:
        """
        Check if exposure should be reduced due to upcoming events.

        Args:
            symbol: Check for specific symbol
            hours_ahead: Hours to look ahead

        Returns:
            (should_reduce, events)
        """
        events = self.get_high_impact_events(hours=hours_ahead)

        if symbol:
            events = [e for e in events if not e.symbols or symbol in e.symbols]

        return len(events) > 0, events

    def add_earnings_event(
        self,
        symbol: str,
        timestamp: datetime,
        eps_forecast: float | None = None,
        _revenue_forecast: float | None = None,
    ) -> EconomicEvent:
        """Add an earnings event."""
        return self.add_event(
            name=f"{symbol} Earnings",
            event_type=EventType.EARNINGS,
            impact=EventImpact.HIGH,
            timestamp=timestamp,
            symbols=[symbol],
            forecast=eps_forecast,
            description=f"Quarterly earnings for {symbol}",
        )

    def add_fed_meeting(
        self,
        timestamp: datetime,
        rate_forecast: float | None = None,
    ) -> EconomicEvent:
        """Add a Fed meeting event."""
        return self.add_event(
            name="FOMC Meeting",
            event_type=EventType.FED_MEETING,
            impact=EventImpact.CRITICAL,
            timestamp=timestamp,
            forecast=rate_forecast,
            description="Federal Reserve FOMC Meeting",
        )

    def add_economic_release(
        self,
        name: str,
        event_type: EventType,
        timestamp: datetime,
        forecast: float | None = None,
        previous: float | None = None,
        impact: EventImpact = EventImpact.MEDIUM,
    ) -> EconomicEvent:
        """Add an economic data release."""
        return self.add_event(
            name=name,
            event_type=event_type,
            impact=impact,
            timestamp=timestamp,
            forecast=forecast,
            previous=previous,
        )

    def add_holiday(
        self,
        date: datetime,
        market: str = "NYSE",
        name: str = "Market Holiday",
    ) -> None:
        """Add a market holiday."""
        if market in self._market_schedules:
            self._market_schedules[market].holidays.append(date)

        self.add_event(
            name=name,
            event_type=EventType.HOLIDAY,
            impact=EventImpact.LOW,
            timestamp=date,
            description=f"{market} closed for {name}",
        )

    def get_market_schedule(self, market: str) -> MarketSchedule | None:
        """Get market schedule."""
        return self._market_schedules.get(market)

    def set_market_schedule(self, schedule: MarketSchedule) -> None:
        """Set market schedule."""
        self._market_schedules[schedule.market] = schedule

    def is_market_open(
        self,
        market: str | None = None,
        timestamp: datetime | None = None,
    ) -> bool:
        """Check if market is open."""
        market = market or self._config.default_market
        schedule = self._market_schedules.get(market)

        if schedule is None:
            return True  # Assume open if no schedule

        return schedule.is_open(timestamp)

    def next_market_open(
        self,
        market: str | None = None,
        timestamp: datetime | None = None,
    ) -> datetime:
        """Get next market open time."""
        market = market or self._config.default_market
        schedule = self._market_schedules.get(market)

        if schedule is None:
            return datetime.now(tz=UTC)

        return schedule.next_open(timestamp)

    def get_trading_session(
        self,
        market: str | None = None,
        timestamp: datetime | None = None,
    ) -> str:
        """
        Get current trading session.

        Returns: "pre_market", "regular", "after_hours", or "closed"
        """
        market = market or self._config.default_market
        schedule = self._market_schedules.get(market)

        if schedule is None:
            return "unknown"

        timestamp = timestamp or datetime.now(tz=UTC)

        if schedule.is_open(timestamp):
            return "regular"
        if schedule.is_pre_market(timestamp):
            return "pre_market"
        if schedule.is_after_hours(timestamp):
            return "after_hours"
        return "closed"

    def get_events_by_type(
        self,
        event_type: EventType,
        hours: float = 24,
    ) -> list[EconomicEvent]:
        """Get events of a specific type."""
        event_filter = EventFilter(
            event_types=[event_type],
            start_date=datetime.now(tz=UTC),
            end_date=datetime.now(tz=UTC) + timedelta(hours=hours),
        )
        return self.get_events(event_filter)

    def get_event_surprises(
        self,
        days: int = 30,
    ) -> list[tuple[EconomicEvent, float]]:
        """Get events with significant surprises."""
        end = datetime.now(tz=UTC)
        start = end - timedelta(days=days)

        event_filter = EventFilter(
            start_date=start,
            end_date=end,
        )

        events = self.get_events(event_filter)
        surprises = []

        for event in events:
            surprise = event.surprise()
            if surprise is not None and abs(surprise) > 0.1:  # > 10% surprise
                surprises.append((event, surprise))

        return sorted(surprises, key=lambda x: abs(x[1]), reverse=True)

    def get_calendar_summary(
        self,
        days: int = 7,
    ) -> dict[str, Any]:
        """Get calendar summary for the next N days."""
        now = datetime.now(tz=UTC)
        end = now + timedelta(days=days)

        event_filter = EventFilter(
            start_date=now,
            end_date=end,
        )

        events = self.get_events(event_filter)

        by_day = defaultdict(list)
        by_impact: defaultdict[str, int] = defaultdict(int)
        by_type: defaultdict[str, int] = defaultdict(int)

        for event in events:
            day = event.timestamp.strftime("%Y-%m-%d")
            by_day[day].append(event.name)
            by_impact[event.impact.value] += 1
            by_type[event.event_type.value] += 1

        return {
            "total_events": len(events),
            "by_day": {k: len(v) for k, v in by_day.items()},
            "by_impact": dict(by_impact),
            "by_type": dict(by_type),
            "high_impact": len(
                [e for e in events if e.impact in [EventImpact.HIGH, EventImpact.CRITICAL]]
            ),
        }

    def clear_past_events(self, days_old: int = 30) -> None:
        """Clear events older than specified days."""
        cutoff = datetime.now(tz=UTC) - timedelta(days=days_old)
        self._events = {k: v for k, v in self._events.items() if v.timestamp > cutoff}

    def summary(self) -> dict[str, Any]:
        """Get calendar summary."""
        return {
            "total_events": len(self._events),
            "upcoming_events": len([e for e in self._events.values() if e.is_upcoming()]),
            "markets": list(self._market_schedules.keys()),
            "config": {
                "default_market": self._config.default_market,
                "blackout_before": self._config.blackout_hours_before_high_impact,
                "blackout_after": self._config.blackout_hours_after_high_impact,
            },
        }

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "summary": self.summary(),
            "upcoming": [e.to_dict() for e in self.get_upcoming_events(hours=48)],
            "markets": {k: v.to_dict() for k, v in self._market_schedules.items()},
        }
