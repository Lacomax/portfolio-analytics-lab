"""
Tests for Event Calendar module.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta, time
from typing import List, Dict

from src.calendar import (
    EventCalendar,
    EconomicEvent,
    EventType,
    EventImpact,
    EventFilter,
    CalendarConfig,
    MarketSchedule,
)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def calendar():
    """Create default calendar."""
    return EventCalendar()


@pytest.fixture
def configured_calendar():
    """Create configured calendar."""
    config = CalendarConfig(
        default_market="NYSE",
        blackout_hours_before_high_impact=0.5,
        blackout_hours_after_high_impact=0.25,
    )
    return EventCalendar(config=config)


@pytest.fixture
def calendar_with_events(calendar):
    """Create calendar with sample events."""
    now = datetime.now()

    # Add various events
    calendar.add_event(
        name="Unemployment Report",
        event_type=EventType.EMPLOYMENT,
        impact=EventImpact.HIGH,
        timestamp=now + timedelta(hours=2),
        country="US",
    )

    calendar.add_event(
        name="GDP Release",
        event_type=EventType.GDP,
        impact=EventImpact.HIGH,
        timestamp=now + timedelta(hours=24),
        country="US",
    )

    calendar.add_event(
        name="AAPL Earnings",
        event_type=EventType.EARNINGS,
        impact=EventImpact.HIGH,
        timestamp=now + timedelta(hours=48),
        symbols=["AAPL"],
    )

    calendar.add_event(
        name="Retail Sales",
        event_type=EventType.RETAIL_SALES,
        impact=EventImpact.MEDIUM,
        timestamp=now + timedelta(hours=72),
    )

    return calendar


# =============================================================================
# EconomicEvent Tests
# =============================================================================


class TestEconomicEvent:
    """Tests for EconomicEvent class."""

    def test_create_event(self):
        """Test creating an event."""
        event = EconomicEvent(
            event_id="evt_1",
            name="GDP Report",
            event_type=EventType.GDP,
            impact=EventImpact.HIGH,
            timestamp=datetime.now() + timedelta(hours=1),
        )

        assert event.name == "GDP Report"
        assert event.event_type == EventType.GDP
        assert event.impact == EventImpact.HIGH

    def test_event_is_upcoming(self):
        """Test upcoming check."""
        future_event = EconomicEvent(
            event_id="evt_1",
            name="Test",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=datetime.now() + timedelta(hours=1),
        )
        assert future_event.is_upcoming()

        past_event = EconomicEvent(
            event_id="evt_2",
            name="Test",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=datetime.now() - timedelta(hours=1),
        )
        assert not past_event.is_upcoming()

    def test_event_time_until(self):
        """Test time until event."""
        event = EconomicEvent(
            event_id="evt_1",
            name="Test",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=datetime.now() + timedelta(hours=2),
        )

        hours = event.hours_until()
        assert 1.9 <= hours <= 2.1

    def test_event_surprise(self):
        """Test surprise calculation."""
        event = EconomicEvent(
            event_id="evt_1",
            name="Test",
            event_type=EventType.GDP,
            impact=EventImpact.HIGH,
            timestamp=datetime.now(),
            forecast=2.0,
            actual=2.5,
        )

        surprise = event.surprise()
        assert surprise == 0.25  # 25% surprise

    def test_event_surprise_none(self):
        """Test surprise when no actual."""
        event = EconomicEvent(
            event_id="evt_1",
            name="Test",
            event_type=EventType.GDP,
            impact=EventImpact.HIGH,
            timestamp=datetime.now(),
            forecast=2.0,
        )

        assert event.surprise() is None

    def test_event_to_dict(self):
        """Test converting to dictionary."""
        event = EconomicEvent(
            event_id="evt_1",
            name="GDP Report",
            event_type=EventType.GDP,
            impact=EventImpact.HIGH,
            timestamp=datetime.now() + timedelta(hours=1),
            country="US",
        )

        d = event.to_dict()
        assert d["name"] == "GDP Report"
        assert d["event_type"] == "gdp"
        assert d["is_upcoming"] == True


# =============================================================================
# MarketSchedule Tests
# =============================================================================


class TestMarketSchedule:
    """Tests for MarketSchedule class."""

    def test_create_schedule(self):
        """Test creating a schedule."""
        schedule = MarketSchedule(
            market="NYSE",
            timezone="America/New_York",
            regular_open=time(9, 30),
            regular_close=time(16, 0),
        )

        assert schedule.market == "NYSE"
        assert schedule.regular_open == time(9, 30)

    def test_is_open_during_hours(self):
        """Test market open check."""
        schedule = MarketSchedule(
            market="TEST",
            timezone="UTC",
            regular_open=time(9, 0),
            regular_close=time(17, 0),
            weekend_closed=True,
        )

        # During market hours on weekday
        weekday_open = datetime(2024, 1, 15, 12, 0)  # Monday
        assert schedule.is_open(weekday_open)

        # Before market hours
        early = datetime(2024, 1, 15, 8, 0)
        assert not schedule.is_open(early)

        # Weekend
        weekend = datetime(2024, 1, 13, 12, 0)  # Saturday
        assert not schedule.is_open(weekend)

    def test_is_pre_market(self):
        """Test pre-market check."""
        schedule = MarketSchedule(
            market="TEST",
            timezone="UTC",
            regular_open=time(9, 30),
            regular_close=time(16, 0),
            pre_market_open=time(4, 0),
        )

        pre_market_time = datetime(2024, 1, 15, 7, 0)
        assert schedule.is_pre_market(pre_market_time)

        regular_time = datetime(2024, 1, 15, 12, 0)
        assert not schedule.is_pre_market(regular_time)

    def test_is_after_hours(self):
        """Test after-hours check."""
        schedule = MarketSchedule(
            market="TEST",
            timezone="UTC",
            regular_open=time(9, 30),
            regular_close=time(16, 0),
            after_hours_close=time(20, 0),
        )

        after_hours_time = datetime(2024, 1, 15, 18, 0)
        assert schedule.is_after_hours(after_hours_time)

        regular_time = datetime(2024, 1, 15, 12, 0)
        assert not schedule.is_after_hours(regular_time)

    def test_holiday_closed(self):
        """Test holiday check."""
        schedule = MarketSchedule(
            market="TEST",
            timezone="UTC",
            regular_open=time(9, 0),
            regular_close=time(17, 0),
            holidays=[datetime(2024, 7, 4)],
        )

        holiday = datetime(2024, 7, 4, 12, 0)
        assert not schedule.is_open(holiday)

    def test_schedule_to_dict(self):
        """Test converting to dictionary."""
        schedule = MarketSchedule(
            market="NYSE",
            timezone="America/New_York",
            regular_open=time(9, 30),
            regular_close=time(16, 0),
        )

        d = schedule.to_dict()
        assert d["market"] == "NYSE"


# =============================================================================
# CalendarConfig Tests
# =============================================================================


class TestCalendarConfig:
    """Tests for CalendarConfig class."""

    def test_default_config(self):
        """Test default configuration."""
        config = CalendarConfig()

        assert config.default_market == "NYSE"
        assert config.blackout_hours_before_high_impact == 0.5

    def test_custom_config(self):
        """Test custom configuration."""
        config = CalendarConfig(
            default_market="NASDAQ",
            blackout_hours_before_high_impact=1.0,
            include_low_impact=False,
        )

        assert config.default_market == "NASDAQ"
        assert config.blackout_hours_before_high_impact == 1.0


# =============================================================================
# Event Management Tests
# =============================================================================


class TestEventManagement:
    """Tests for event management."""

    def test_add_event(self, calendar):
        """Test adding an event."""
        event = calendar.add_event(
            name="GDP Report",
            event_type=EventType.GDP,
            impact=EventImpact.HIGH,
            timestamp=datetime.now() + timedelta(hours=1),
        )

        assert event is not None
        assert event.name == "GDP Report"

    def test_add_event_with_details(self, calendar):
        """Test adding event with all details."""
        event = calendar.add_event(
            name="Employment Report",
            event_type=EventType.EMPLOYMENT,
            impact=EventImpact.HIGH,
            timestamp=datetime.now() + timedelta(hours=2),
            symbols=["SPY", "QQQ"],
            country="US",
            forecast=3.5,
            previous=3.7,
            description="Monthly jobs report",
        )

        assert event.symbols == ["SPY", "QQQ"]
        assert event.forecast == 3.5

    def test_get_event(self, calendar):
        """Test getting event by ID."""
        event = calendar.add_event(
            name="Test",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=datetime.now() + timedelta(hours=1),
        )

        retrieved = calendar.get_event(event.event_id)
        assert retrieved.name == "Test"

    def test_update_event_actual(self, calendar):
        """Test updating event with actual value."""
        event = calendar.add_event(
            name="GDP",
            event_type=EventType.GDP,
            impact=EventImpact.HIGH,
            timestamp=datetime.now(),
            forecast=2.0,
        )

        calendar.update_event_actual(event.event_id, 2.5)

        updated = calendar.get_event(event.event_id)
        assert updated.actual == 2.5

    def test_remove_event(self, calendar):
        """Test removing an event."""
        event = calendar.add_event(
            name="Test",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=datetime.now(),
        )

        calendar.remove_event(event.event_id)

        assert calendar.get_event(event.event_id) is None


# =============================================================================
# Event Query Tests
# =============================================================================


class TestEventQueries:
    """Tests for event queries."""

    def test_get_events(self, calendar_with_events):
        """Test getting all events."""
        events = calendar_with_events.get_events()

        assert len(events) == 4

    def test_get_events_by_type(self, calendar_with_events):
        """Test filtering by type."""
        filter = EventFilter(event_types=[EventType.EARNINGS])
        events = calendar_with_events.get_events(filter)

        assert len(events) == 1
        assert events[0].event_type == EventType.EARNINGS

    def test_get_events_by_impact(self, calendar_with_events):
        """Test filtering by impact."""
        filter = EventFilter(impacts=[EventImpact.HIGH])
        events = calendar_with_events.get_events(filter)

        assert len(events) == 3
        assert all(e.impact == EventImpact.HIGH for e in events)

    def test_get_events_by_symbol(self, calendar_with_events):
        """Test filtering by symbol."""
        filter = EventFilter(symbols=["AAPL"])
        events = calendar_with_events.get_events(filter)

        assert len(events) == 1
        assert "AAPL" in events[0].symbols

    def test_get_events_by_country(self, calendar_with_events):
        """Test filtering by country."""
        filter = EventFilter(countries=["US"])
        events = calendar_with_events.get_events(filter)

        assert len(events) >= 2

    def test_get_events_by_date_range(self, calendar):
        """Test filtering by date range."""
        now = datetime.now()

        calendar.add_event(
            name="Event 1",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=now + timedelta(hours=1),
        )
        calendar.add_event(
            name="Event 2",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=now + timedelta(hours=48),
        )

        filter = EventFilter(
            start_date=now,
            end_date=now + timedelta(hours=24),
        )
        events = calendar.get_events(filter)

        assert len(events) == 1
        assert events[0].name == "Event 1"

    def test_get_upcoming_events(self, calendar_with_events):
        """Test getting upcoming events."""
        events = calendar_with_events.get_upcoming_events(hours=48)

        assert len(events) >= 2
        assert all(e.is_upcoming() for e in events)

    def test_get_events_for_symbol(self, calendar_with_events):
        """Test getting events for a symbol."""
        events = calendar_with_events.get_events_for_symbol("AAPL", hours=100)

        assert len(events) == 1
        assert events[0].name == "AAPL Earnings"

    def test_get_high_impact_events(self, calendar_with_events):
        """Test getting high impact events."""
        events = calendar_with_events.get_high_impact_events(hours=100)

        assert len(events) >= 2
        assert all(e.impact in [EventImpact.HIGH, EventImpact.CRITICAL] for e in events)


# =============================================================================
# Blackout Period Tests
# =============================================================================


class TestBlackoutPeriods:
    """Tests for blackout periods."""

    def test_is_blackout_before_event(self, configured_calendar):
        """Test blackout before high impact event."""
        # Add event 20 minutes from now
        configured_calendar.add_event(
            name="Test Event",
            event_type=EventType.FED_MEETING,
            impact=EventImpact.HIGH,
            timestamp=datetime.now() + timedelta(minutes=20),
        )

        is_blackout, event = configured_calendar.is_blackout_period()

        assert is_blackout
        assert event is not None
        assert event.name == "Test Event"

    def test_no_blackout_before_low_impact(self, configured_calendar):
        """Test no blackout before low impact event."""
        configured_calendar.add_event(
            name="Low Impact",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=datetime.now() + timedelta(minutes=20),
        )

        is_blackout, event = configured_calendar.is_blackout_period()

        assert not is_blackout

    def test_blackout_for_symbol(self, configured_calendar):
        """Test blackout for specific symbol."""
        configured_calendar.add_event(
            name="AAPL Event",
            event_type=EventType.EARNINGS,
            impact=EventImpact.HIGH,
            timestamp=datetime.now() + timedelta(minutes=20),
            symbols=["AAPL"],
        )

        is_blackout_aapl, _ = configured_calendar.is_blackout_period(symbol="AAPL")
        is_blackout_googl, _ = configured_calendar.is_blackout_period(symbol="GOOGL")

        assert is_blackout_aapl
        assert not is_blackout_googl


# =============================================================================
# Exposure Reduction Tests
# =============================================================================


class TestExposureReduction:
    """Tests for exposure reduction recommendations."""

    def test_should_reduce_exposure(self, configured_calendar):
        """Test exposure reduction recommendation."""
        configured_calendar.add_event(
            name="Fed Meeting",
            event_type=EventType.FED_MEETING,
            impact=EventImpact.CRITICAL,
            timestamp=datetime.now() + timedelta(minutes=30),
        )

        should_reduce, events = configured_calendar.should_reduce_exposure(hours_ahead=1.0)

        assert should_reduce
        assert len(events) >= 1

    def test_no_reduction_when_no_events(self, configured_calendar):
        """Test no reduction when no upcoming events."""
        should_reduce, events = configured_calendar.should_reduce_exposure(hours_ahead=1.0)

        assert not should_reduce
        assert len(events) == 0


# =============================================================================
# Convenience Event Methods Tests
# =============================================================================


class TestConvenienceEventMethods:
    """Tests for convenience event methods."""

    def test_add_earnings_event(self, calendar):
        """Test adding earnings event."""
        event = calendar.add_earnings_event(
            symbol="AAPL",
            timestamp=datetime.now() + timedelta(days=1),
            eps_forecast=1.50,
        )

        assert event.event_type == EventType.EARNINGS
        assert event.impact == EventImpact.HIGH
        assert "AAPL" in event.symbols

    def test_add_fed_meeting(self, calendar):
        """Test adding Fed meeting."""
        event = calendar.add_fed_meeting(
            timestamp=datetime.now() + timedelta(days=7),
            rate_forecast=5.25,
        )

        assert event.event_type == EventType.FED_MEETING
        assert event.impact == EventImpact.CRITICAL

    def test_add_economic_release(self, calendar):
        """Test adding economic release."""
        event = calendar.add_economic_release(
            name="CPI Report",
            event_type=EventType.INFLATION,
            timestamp=datetime.now() + timedelta(days=2),
            forecast=3.2,
            previous=3.0,
        )

        assert event.event_type == EventType.INFLATION
        assert event.forecast == 3.2

    def test_add_holiday(self, calendar):
        """Test adding holiday."""
        # Use future date for holiday
        future_holiday = datetime.now() + timedelta(days=30)

        calendar.add_holiday(
            date=future_holiday,
            market="NYSE",
            name="Holiday",
        )

        events = calendar.get_events_by_type(EventType.HOLIDAY, hours=8760)
        assert len(events) >= 1


# =============================================================================
# Market Schedule Tests
# =============================================================================


class TestMarketScheduleIntegration:
    """Tests for market schedule integration."""

    def test_default_schedules(self, calendar):
        """Test default market schedules exist."""
        nyse = calendar.get_market_schedule("NYSE")
        nasdaq = calendar.get_market_schedule("NASDAQ")

        assert nyse is not None
        assert nasdaq is not None
        assert nyse.regular_open == time(9, 30)

    def test_set_market_schedule(self, calendar):
        """Test setting custom schedule."""
        schedule = MarketSchedule(
            market="CUSTOM",
            timezone="UTC",
            regular_open=time(8, 0),
            regular_close=time(18, 0),
        )

        calendar.set_market_schedule(schedule)

        retrieved = calendar.get_market_schedule("CUSTOM")
        assert retrieved.regular_open == time(8, 0)

    def test_get_trading_session(self, calendar):
        """Test getting trading session."""
        session = calendar.get_trading_session("NYSE")

        assert session in ["pre_market", "regular", "after_hours", "closed"]


# =============================================================================
# Event Surprise Tests
# =============================================================================


class TestEventSurprises:
    """Tests for event surprises."""

    def test_get_event_surprises(self, calendar):
        """Test getting event surprises."""
        now = datetime.now()

        # Add past event with surprise
        event = calendar.add_event(
            name="GDP",
            event_type=EventType.GDP,
            impact=EventImpact.HIGH,
            timestamp=now - timedelta(days=5),
            forecast=2.0,
        )
        calendar.update_event_actual(event.event_id, 2.5)

        surprises = calendar.get_event_surprises(days=30)

        assert len(surprises) >= 1
        assert surprises[0][1] == 0.25  # 25% surprise


# =============================================================================
# Calendar Summary Tests
# =============================================================================


class TestCalendarSummary:
    """Tests for calendar summary."""

    def test_get_calendar_summary(self, calendar_with_events):
        """Test getting calendar summary."""
        summary = calendar_with_events.get_calendar_summary(days=7)

        assert "total_events" in summary
        assert "by_day" in summary
        assert "by_impact" in summary
        assert summary["total_events"] >= 3

    def test_summary(self, calendar_with_events):
        """Test engine summary."""
        summary = calendar_with_events.summary()

        assert "total_events" in summary
        assert "upcoming_events" in summary
        assert "markets" in summary

    def test_to_dict(self, calendar_with_events):
        """Test converting to dictionary."""
        d = calendar_with_events.to_dict()

        assert "summary" in d
        assert "upcoming" in d
        assert "markets" in d


# =============================================================================
# Cleanup Tests
# =============================================================================


class TestCleanup:
    """Tests for cleanup operations."""

    def test_clear_past_events(self, calendar):
        """Test clearing past events."""
        now = datetime.now()

        # Add past event
        calendar.add_event(
            name="Old Event",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=now - timedelta(days=60),
        )

        # Add recent event
        calendar.add_event(
            name="Recent Event",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=now - timedelta(days=10),
        )

        calendar.clear_past_events(days_old=30)

        events = calendar.get_events()
        assert len(events) == 1
        assert events[0].name == "Recent Event"


# =============================================================================
# Callback Tests
# =============================================================================


class TestCallbacks:
    """Tests for callback system."""

    def test_add_callback(self, calendar):
        """Test adding a callback."""
        events_received = []

        def callback(event, data):
            events_received.append(event)

        calendar.add_callback(callback)
        calendar.add_event(
            name="Test",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=datetime.now() + timedelta(hours=1),
        )

        assert "event_added" in events_received

    def test_remove_callback(self, calendar):
        """Test removing a callback."""
        events_received = []

        def callback(event, data):
            events_received.append(event)

        calendar.add_callback(callback)
        calendar.remove_callback(callback)
        calendar.add_event(
            name="Test",
            event_type=EventType.OTHER,
            impact=EventImpact.LOW,
            timestamp=datetime.now() + timedelta(hours=1),
        )

        assert len(events_received) == 0


# =============================================================================
# Edge Cases
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases."""

    def test_no_events(self, calendar):
        """Test with no events."""
        events = calendar.get_events()
        assert len(events) == 0

        summary = calendar.get_calendar_summary()
        assert summary["total_events"] == 0

    def test_many_events(self, calendar):
        """Test with many events."""
        now = datetime.now()

        for i in range(100):
            calendar.add_event(
                name=f"Event {i}",
                event_type=EventType.OTHER,
                impact=EventImpact.LOW,
                timestamp=now + timedelta(hours=i),
            )

        events = calendar.get_events()
        assert len(events) == 100

    def test_same_timestamp_events(self, calendar):
        """Test events at same time."""
        now = datetime.now() + timedelta(hours=1)

        calendar.add_event(
            name="Event A",
            event_type=EventType.GDP,
            impact=EventImpact.HIGH,
            timestamp=now,
        )
        calendar.add_event(
            name="Event B",
            event_type=EventType.EMPLOYMENT,
            impact=EventImpact.HIGH,
            timestamp=now,
        )

        events = calendar.get_events()
        assert len(events) == 2


# =============================================================================
# Integration Tests
# =============================================================================


class TestIntegration:
    """Integration tests."""

    def test_full_workflow(self):
        """Test complete calendar workflow."""
        config = CalendarConfig(
            default_market="NYSE",
            blackout_hours_before_high_impact=0.5,
        )
        calendar = EventCalendar(config=config)

        now = datetime.now()

        # Add various events
        calendar.add_earnings_event("AAPL", now + timedelta(days=1))
        calendar.add_fed_meeting(now + timedelta(days=7))
        calendar.add_economic_release(
            "CPI",
            EventType.INFLATION,
            now + timedelta(days=14),
            forecast=3.0,
        )
        calendar.add_holiday(now + timedelta(days=30), "NYSE", "Holiday")

        # Query events
        upcoming = calendar.get_upcoming_events(hours=24 * 30)
        assert len(upcoming) >= 3

        high_impact = calendar.get_high_impact_events(hours=24 * 30)
        assert len(high_impact) >= 2

        # Check summary
        summary = calendar.get_calendar_summary(days=60)
        assert summary["total_events"] >= 4

    def test_trading_decision_workflow(self, calendar):
        """Test workflow for trading decisions."""
        now = datetime.now()

        # High impact event coming up
        calendar.add_event(
            name="Fed Announcement",
            event_type=EventType.FED_MEETING,
            impact=EventImpact.CRITICAL,
            timestamp=now + timedelta(minutes=20),
        )

        # Check if should reduce exposure
        should_reduce, events = calendar.should_reduce_exposure(hours_ahead=1.0)
        assert should_reduce

        # Check if in blackout
        is_blackout, event = calendar.is_blackout_period()
        assert is_blackout
        assert event.name == "Fed Announcement"
