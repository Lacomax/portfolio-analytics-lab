"""Exception hierarchy smoke tests."""

import pytest

from src.persistence.trading_db.exceptions import (
    AppendOnlyViolation,
    ReconciliationError,
    SchemaVersionError,
    TradingDBError,
    TradingDBWriteContention,
)


def test_all_subclass_tradingdberror():
    for exc_cls in (
        AppendOnlyViolation,
        ReconciliationError,
        SchemaVersionError,
        TradingDBWriteContention,
    ):
        assert issubclass(exc_cls, TradingDBError)


def test_tradingdberror_is_exception():
    assert issubclass(TradingDBError, Exception)


def test_raises_and_catches():
    with pytest.raises(TradingDBError):
        raise ReconciliationError("drift")
    with pytest.raises(AppendOnlyViolation):
        raise AppendOnlyViolation("nope")
