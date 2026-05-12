"""Per-workspace billing meter — idle vs active hour accounting.

Buckets:
- ``idle_seconds`` accumulates while the workspace exists but is in any of
  the non-running statuses (stopped, starting, stopping).
- ``active_seconds`` accumulates while the workspace is RUNNING.

The meter advances lazily — every status change and every read path calls
:func:`advance_meter` so the persisted counters stay close to truth without
a background ticker. For a single-tenant prototype that's accurate enough;
the hosted product can move this onto a separate metering service.
"""

from __future__ import annotations

from chompute.api.models import (
    BillingPeriodResponse,
    Workspace,
    WorkspaceStatus,
    WorkspaceUsage,
    utcnow,
)

HOURS_PER_MONTH = 24 * 30


def advance_meter(workspace: Workspace) -> Workspace:
    """Return a copy of ``workspace`` with idle/active counters updated to now."""
    now = utcnow()
    if workspace.metered_at is None:
        return workspace.model_copy(update={"metered_at": now})
    elapsed = (now - workspace.metered_at).total_seconds()
    if elapsed <= 0:
        return workspace.model_copy(update={"metered_at": now})
    if workspace.status == WorkspaceStatus.RUNNING:
        return workspace.model_copy(
            update={
                "active_seconds": workspace.active_seconds + elapsed,
                "metered_at": now,
            }
        )
    return workspace.model_copy(
        update={
            "idle_seconds": workspace.idle_seconds + elapsed,
            "metered_at": now,
        }
    )


def workspace_usage(workspace: Workspace) -> WorkspaceUsage:
    """Render a billing snapshot — meter is advanced first so totals are current."""
    metered = advance_meter(workspace)
    idle_hours = metered.idle_seconds / 3600.0
    active_hours = metered.active_seconds / 3600.0
    idle_cost = idle_hours * metered.pricing.idle_rate_per_hour_usd
    active_cost = active_hours * metered.pricing.active_rate_per_hour_usd
    total = idle_cost + active_cost
    # Projected month: extrapolate from the dominant current rate (or idle when stopped).
    rate = (
        metered.pricing.active_rate_per_hour_usd
        if metered.status == WorkspaceStatus.RUNNING
        else metered.pricing.idle_rate_per_hour_usd
    )
    projected = rate * HOURS_PER_MONTH
    return WorkspaceUsage(
        name=metered.name,
        status=metered.status,
        idle_seconds=metered.idle_seconds,
        active_seconds=metered.active_seconds,
        idle_cost_usd=idle_cost,
        active_cost_usd=active_cost,
        total_cost_usd=total,
        projected_monthly_cost_usd=projected,
    )


def billing_period(workspaces: list[Workspace]) -> BillingPeriodResponse:
    """Aggregate usage across every workspace into a single response."""
    usages = [workspace_usage(w) for w in workspaces]
    grand = sum(u.total_cost_usd for u in usages)
    return BillingPeriodResponse(workspaces=usages, grand_total_usd=grand)
