"""Unit tests for the billing meter."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from chompute.api.billing import advance_meter, billing_period, workspace_usage
from chompute.api.models import Pricing, Workspace, WorkspaceStatus


def _make(status: WorkspaceStatus, metered_at: datetime | None) -> Workspace:
    return Workspace(
        id="ws_1",
        name="demo",
        region="local",
        node_id="mm-local-01",
        status=status,
        mcp_endpoint="ws://x/mcp",
        pricing=Pricing(idle_rate_per_hour_usd=0.03, active_rate_per_hour_usd=0.08),
        created_at=datetime(2026, 5, 12, tzinfo=UTC),
        metered_at=metered_at,
    )


def test_first_advance_just_sets_metered_at() -> None:
    ws = _make(WorkspaceStatus.STOPPED, metered_at=None)
    advanced = advance_meter(ws)
    assert advanced.idle_seconds == 0.0
    assert advanced.active_seconds == 0.0
    assert advanced.metered_at is not None


def test_advance_in_running_credits_active_seconds() -> None:
    past = datetime.now(tz=UTC) - timedelta(seconds=120)
    ws = _make(WorkspaceStatus.RUNNING, metered_at=past)
    advanced = advance_meter(ws)
    assert advanced.active_seconds >= 119
    assert advanced.idle_seconds == 0.0


def test_advance_in_stopped_credits_idle_seconds() -> None:
    past = datetime.now(tz=UTC) - timedelta(seconds=60)
    ws = _make(WorkspaceStatus.STOPPED, metered_at=past)
    advanced = advance_meter(ws)
    assert advanced.idle_seconds >= 59
    assert advanced.active_seconds == 0.0


def test_workspace_usage_costs_match_rates() -> None:
    ws = _make(WorkspaceStatus.STOPPED, metered_at=None)
    ws = ws.model_copy(
        update={
            "idle_seconds": 3600.0,  # 1 hour idle
            "active_seconds": 1800.0,  # 30 min active
            "metered_at": datetime.now(tz=UTC),
        }
    )
    usage = workspace_usage(ws)
    # idle 1hr * $0.03 = $0.03, active 0.5hr * $0.08 = $0.04
    # advance_meter ticks idle by the few microseconds since metered_at, so
    # compare with a loose tolerance rather than exact equality.
    assert abs(usage.idle_cost_usd - 0.03) < 1e-4
    assert abs(usage.active_cost_usd - 0.04) < 1e-4
    assert abs(usage.total_cost_usd - 0.07) < 1e-4


def test_projected_uses_status_appropriate_rate() -> None:
    idle_ws = _make(WorkspaceStatus.STOPPED, metered_at=datetime.now(tz=UTC))
    running_ws = _make(WorkspaceStatus.RUNNING, metered_at=datetime.now(tz=UTC))
    # 24*30=720 hours
    assert abs(workspace_usage(idle_ws).projected_monthly_cost_usd - 0.03 * 720) < 1e-9
    assert abs(workspace_usage(running_ws).projected_monthly_cost_usd - 0.08 * 720) < 1e-9


def test_billing_period_aggregates_grand_total() -> None:
    a = _make(WorkspaceStatus.STOPPED, metered_at=datetime.now(tz=UTC)).model_copy(
        update={"name": "a", "idle_seconds": 7200.0}
    )
    b = _make(WorkspaceStatus.RUNNING, metered_at=datetime.now(tz=UTC)).model_copy(
        update={"name": "b", "active_seconds": 3600.0}
    )
    period = billing_period([a, b])
    # a: 2hr * 0.03 = 0.06; b: 1hr * 0.08 = 0.08; total = 0.14
    # workspace_usage advances the meter so allow a tiny float drift.
    assert abs(period.grand_total_usd - 0.14) < 1e-4
