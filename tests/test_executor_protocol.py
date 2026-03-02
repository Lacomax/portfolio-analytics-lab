"""Tests for executor protocol and result dataclass."""

from __future__ import annotations

from src.core.executor import ExecutorResult


class TestExecutorResult:
    def test_success_result(self):
        r = ExecutorResult(
            success=True,
            fill_price=100.5,
            fill_shares=10,
            commission=2.0,
            order_ids={"parent": 42},
            error=None,
        )
        assert r.success is True
        assert r.fill_price == 100.5
        assert r.order_ids == {"parent": 42}

    def test_failure_result(self):
        r = ExecutorResult(
            success=False,
            fill_price=None,
            fill_shares=None,
            commission=0.0,
            order_ids=None,
            error="IB timeout",
        )
        assert r.success is False
        assert r.error == "IB timeout"

    def test_paper_result_no_fill_details(self):
        r = ExecutorResult(
            success=True,
            fill_price=None,
            fill_shares=None,
            commission=1.5,
            order_ids=None,
            error=None,
        )
        assert r.success is True
        assert r.fill_price is None
        assert r.order_ids is None
