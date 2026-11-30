import copy
import json
import math
from decimal import Decimal, ROUND_HALF_UP
from io import StringIO
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Career Venture Lab | ROB-2", layout="wide")


def money(val) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def default_state(team_id: str = "TEAM-ROB-01") -> dict:
    return {
        "team_id": team_id,
        "course": "Precalculus",
        "pathway_id": "ROB-2",
        "selected_level": "Applied",
        "snapshot_id": "SNAP-0001",
        "state_version": 1,
        "simulation_date": "2027-01-01",
        "base_period": "monthly",
        "currency": "USD",
        "params": {
            "base_price": 120.0,
            "D0": 40,
            "staff_hours": 90.0,
            "hours_per_unit": 3.0,
            "equipment_assets": 4000.0,
            "owner_contribution": 12000.0,
            "pre_opening_expense": 0.0,
            "opening_cash": 5000.0,
            "opening_stock_units": 100,
            "component_unit_cost": 30.0,
            "restock_units": 0,
            "defect_rate": 0.0,
            "v_components": 30.0,
            "v_assembly": 20.0,
            "v_packaging": 10.0,
            "v_warranty": 5.0,
            "f_workspace": 250.0,
            "f_software": 100.0,
            "f_maintenance": 150.0,
            "f_admin": 100.0,
        },
        "cash": 5000.0,
        "stock_units": 100,
        "retained_earnings": 0.0,
        "ledger": [],
        "processed_run_ids": [],
        "decisions": [],
    }


def compute_month_step(
    state: dict,
    month_str: str,
    requested: int,
    ad_cost: float = 0.0,
    capacity_override: int | None = None,
    restock_units: int | None = None,
    defect_rate: float | None = None,
    price_override: float | None = None,
) -> dict:
    p = state["params"]
    price = money(price_override if price_override is not None else p["base_price"])
    req = int(requested)
    if req < 0:
        raise ValueError("Requested units must be nonnegative.")

    restock = int(restock_units if restock_units is not None else p["restock_units"])
    d_rate = float(defect_rate if defect_rate is not None else p["defect_rate"])
    if not (0.0 <= d_rate <= 1.0):
        raise ValueError("Defect rate must be in [0, 1].")

    if capacity_override is not None:
        capacity = int(capacity_override)
        mode = "FIXTURE_OVERRIDE"
    else:
        capacity = math.floor(p["staff_hours"] / p["hours_per_unit"])
        mode = "NORMAL_DERIVED"

    available_stock = int(state["stock_units"]) + restock
    attempted = min(req, capacity, available_stock)
    failed = math.floor(attempted * d_rate)
    sold = attempted - failed
    lost_demand = max(0, req - attempted)

    comp_unit = money(p["v_components"])
    non_comp_unit = money(p["v_assembly"]) + money(p["v_packaging"]) + money(p["v_warranty"])
    var_per_unit = comp_unit + non_comp_unit
    fixed_total = (
        money(p["f_workspace"])
        + money(p["f_software"])
        + money(p["f_maintenance"])
        + money(p["f_admin"])
    )
    ad_dec = money(ad_cost)

    revenue = price * Decimal(sold)
    component_expense = comp_unit * Decimal(attempted)
    non_comp_expense = non_comp_unit * Decimal(attempted)
    variable_expense = component_expense + non_comp_expense
    total_expense = variable_expense + fixed_total + ad_dec
    operating_profit = revenue - total_expense

    restock_cash_outflow = money(p["component_unit_cost"]) * Decimal(restock)
    cash_inflow = revenue
    cash_outflow = restock_cash_outflow + non_comp_expense + fixed_total + ad_dec
    opening_cash = money(state["cash"])
    closing_cash = opening_cash + cash_inflow - cash_outflow

    ending_stock_units = available_stock - attempted
    ending_inventory_value = money(p["component_unit_cost"]) * Decimal(ending_stock_units)

    return {
        "month": month_str,
        "mode": mode,
        "price": float(price),
        "requested": req,
        "capacity": capacity,
        "attempted": attempted,
        "failed": failed,
        "sold": sold,
        "lost_demand": lost_demand,
        "restock_units": restock,
        "opening_stock_units": int(state["stock_units"]),
        "ending_stock_units": ending_stock_units,
        "ending_inventory_value": float(ending_inventory_value),
        "revenue": float(revenue),
        "component_expense": float(component_expense),
        "non_comp_expense": float(non_comp_expense),
        "variable_expense": float(variable_expense),
        "fixed_expense": float(fixed_total),
        "ad_cost": float(ad_dec),
        "total_expense": float(total_expense),
        "profit": float(operating_profit),
        "opening_cash": float(opening_cash),
        "closing_cash": float(closing_cash),
    }


def apply_step(state: dict, run_id: str, step_result: dict) -> tuple[bool, str]:
    if run_id in state["processed_run_ids"]:
        return False, f"Duplicate run_id '{run_id}' rejected; no transaction recorded."

    entry = {
        "transaction_id": f"TX-{len(state['ledger']) + 1:04d}",
        "run_id": run_id,
        "date": f"{step_result['month']}-28",
        "state_version": state["state_version"],
        **step_result,
    }
    state["ledger"].append(entry)
    state["processed_run_ids"].append(run_id)
    state["cash"] = step_result["closing_cash"]
    state["stock_units"] = step_result["ending_stock_units"]
    state["retained_earnings"] = float(money(state["retained_earnings"]) + money(step_result["profit"]))
    state["state_version"] += 1
    state["snapshot_id"] = f"SNAP-{state['state_version']:04d}"
    state["simulation_date"] = entry["date"]
    return True, f"Recorded {entry['transaction_id']} (state_version -> v{state['state_version']})."


if "sim_state" not in st.session_state:
    st.session_state.sim_state = default_state()

state = st.session_state.sim_state

st.title("Career Venture Lab — Robotics Kit & Repair Studio (ROB-2)")
st.caption(
    f"Team: {state['team_id']} | Course: {state['course']} ({state['selected_level']}) | "
    f"Snapshot: {state['snapshot_id']} (v{state['state_version']}) | Stage 1 Deterministic Engine"
)

tabs = st.tabs([
    "1. Overview & Ledger",
    "2. Inputs & Startup Capital",
    "3. Math Skills (Precalculus Applied)",
    "4. Fixture & Acceptance Tests",
    "5. Save / Load & Stage 2–4 Roadmap",
])

# --- TAB 1: OVERVIEW ---
with tabs[0]:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Spendable Cash", f"${state['cash']:,.2f}")
    c2.metric("Component Stock", f"{state['stock_units']} sets (${state['stock_units'] * 30:,.2f})")
    derived_cap = math.floor(state["params"]["staff_hours"] / state["params"]["hours_per_unit"])
    c3.metric("Normal Capacity", f"{derived_cap} kits/mo
