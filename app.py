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
    c3.metric("Normal Capacity", f"{derived_cap} kits/mo")
    c4.metric("Retained Earnings", f"${state['retained_earnings']:,.2f}")

    st.subheader("Simulate One Monthly Period (Normal Mode)")
    with st.form("run_normal_month"):
        col_a, col_b, col_c, col_d = st.columns(4)
        sim_month = col_a.text_input("Month (YYYY-MM)", value="2027-01")
        sim_req = col_b.number_input("Requested Kits", min_value=0, value=int(state["params"]["D0"]), step=1)
        sim_restock = col_c.number_input("Restock Units ($30/set cash)", min_value=0, value=0, step=1)
        sim_ad = col_d.number_input("Approved Own-Ad Expense ($)", min_value=0.0, value=0.0, step=10.0)
        run_id_input = st.text_input("Unique Run ID", value=f"RUN-{sim_month}-v{state['state_version']}")
        submitted = st.form_submit_button("Approve & Advance Simulation Once")
        if submitted:
            res = compute_month_step(
                state,
                month_str=sim_month,
                requested=int(sim_req),
                ad_cost=float(sim_ad),
                restock_units=int(sim_restock),
            )
            ok, msg = apply_step(state, run_id_input.strip(), res)
            (st.success if ok else st.warning)(msg)
            st.rerun()

    st.subheader("Dated Event Ledger (Actual Simulated Transactions)")
    if state["ledger"]:
        df_ledger = pd.DataFrame(state["ledger"])
        st.dataframe(df_ledger, use_container_width=True)
        st.download_button(
            "Download Ledger CSV",
            data=df_ledger.to_csv(index=False),
            file_name=f"{state['team_id']}_ledger_v{state['state_version']}.csv",
            mime="text/csv",
        )
    else:
        st.info("No simulated transactions yet. Run a month above or run the Stage 1 fixture in Tab 4.")

# --- TAB 2: INPUTS & STARTUP CAPITAL ---
with tabs[1]:
    st.subheader("Startup Financing & Opening Balances (Fictional Teaching Defaults)")
    st.markdown(
        "- **Owner Contribution:** `$12,000` | **Equipment Assets:** `$4,000` | "
        "**Opening Inventory:** `$3,000` (100 sets @ `$30`) | **Post-Startup Cash:** `$5,000`"
    )
    if st.button("Reset Simulation to Opening Post-Startup State"):
        st.session_state.sim_state = default_state(state["team_id"])
        st.success("Reset to opening post-startup state (v1).")
        st.rerun()

    st.subheader("Editable Operating & Cost Parameters")
    p = state["params"]
    col1, col2, col3 = st.columns(3)
    with col1:
        p["base_price"] = st.number_input("Base Price p0 ($/kit)", min_value=0.01, value=float(p["base_price"]))
        p["D0"] = st.number_input("Baseline Demand D0 (kits/mo)", min_value=0, value=int(p["D0"]), step=1)
        p["staff_hours"] = st.number_input("Staff Hours / Month", min_value=0.0, value=float(p["staff_hours"]))
        p["hours_per_unit"] = st.number_input("Hours per Kit", min_value=0.1, value=float(p["hours_per_unit"]))
        p["defect_rate"] = st.slider("Defect Rate [0, 1]", 0.0, 1.0, float(p["defect_rate"]), 0.01)
    with col2:
        st.markdown("**Variable Cost per Attempted Kit**")
        p["v_components"] = st.number_input("Components COGS ($/kit)", min_value=0.0, value=float(p["v_components"]))
        p["v_assembly"] = st.number_input("Assembly Labor ($/kit)", min_value=0.0, value=float(p["v_assembly"]))
        p["v_packaging"] = st.number_input("Packaging ($/kit)", min_value=0.0, value=float(p["v_packaging"]))
        p["v_warranty"] = st.number_input("Warranty/Rework ($/kit)", min_value=0.0, value=float(p["v_warranty"]))
        v_sum = p["v_components"] + p["v_assembly"] + p["v_packaging"] + p["v_warranty"]
        st.info(f"Total Variable Cost: **${v_sum:.2f} / attempted kit**")
    with col3:
        st.markdown("**Monthly Fixed Expenses**")
        p["f_workspace"] = st.number_input("Workspace ($/mo)", min_value=0.0, value=float(p["f_workspace"]))
        p["f_software"] = st.number_input("Software ($/mo)", min_value=0.0, value=float(p["f_software"]))
        p["f_maintenance"] = st.number_input("Equipment Maintenance ($/mo)", min_value=0.0, value=float(p["f_maintenance"]))
        p["f_admin"] = st.number_input("Admin ($/mo)", min_value=0.0, value=float(p["f_admin"]))
        f_sum = p["f_workspace"] + p["f_software"] + p["f_maintenance"] + p["f_admin"]
        st.info(f"Total Fixed Expense: **${f_sum:.2f} / month**")

# --- TAB 3: MATH SKILLS PANEL ---
with tabs[2]:
    st.subheader("Math Skills & Challenge Level Panel — Precalculus (Applied)")
    st.markdown(
        """
        - **Course & Pathway:** Precalculus (`ROB-2`) | **Approved Level:** `Applied`
        - **Business Question:** How does kit price $p$ compose through linear demand $q(p)$ and capacity-capped sales $s(p)$ to determine revenue, cost, and profit?
        - **Composed Equations (Continuous Analysis View):**
          - Demand: $q(p) = \\max(0, 2D_0 - (D_0/p_0)p)$ on domain $0 \\le p \\le 2p_0$
          - Capacity-Constrained Sales: $s(p) = \\min(\\text{capacity}, q(p))$
          - Revenue: $R(p) = p \\cdot s(p)$ | Total Cost: $C(s(p)) = F + v \\cdot s(p)$ | Profit: $P(p) = R(p) - C(s(p))$
        - **Note:** Continuous curves below are scenario projections (not ledger entries). Ledger transactions floor sales to integer kits.
        """
    )

    p = state["params"]
    p0 = p["base_price"]
    d0 = p["D0"]
    v_unit = p["v_components"] + p["v_assembly"] + p["v_packaging"] + p["v_warranty"]
    f_fixed = p["f_workspace"] + p["f_software"] + p["f_maintenance"] + p["f_admin"]
    cap = math.floor(p["staff_hours"] / p["hours_per_unit"])
    breakpoint_p = p0 * (2.0 - cap / d0) if d0 > 0 else 0.0

    prices = np.linspace(0, 2 * p0, 241)
    q_vals = np.maximum(0.0, 2 * d0 - (d0 / p0) * prices)
    s_cont = np.minimum(cap, q_vals)
    r_cont = prices * s_cont
    c_cont = f_fixed + v_unit * s_cont
    prof_cont = r_cont - c_cont

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=prices, y=r_cont, name="Revenue R(p) ($)", line=dict(color="#1f77b4", width=2)))
    fig.add_trace(go.Scatter(x=prices, y=c_cont, name="Cost C(s(p)) ($)", line=dict(color="#ff7f0e", width=2, dash="dash")))
    fig.add_trace(go.Scatter(x=prices, y=prof_cont, name="Profit P(p) ($)", line=dict(color="#2ca02c", width=3)))
    fig.add_hline(y=0, line_dash="dot", line_color="black", annotation_text="Zero Profit ($0)")
    if 0 <= breakpoint_p <= 2 * p0:
        fig.add_vline(
            x=breakpoint_p,
            line_dash="dashdot",
            line_color="#9467bd",
            annotation_text=f"Capacity Breakpoint p=${breakpoint_p:.2f}",
        )
    fig.update_layout(
        title=f"ROB-2 Applied Composed Functions (Snapshot {state['snapshot_id']}, cap={cap} kits/mo)",
        xaxis_title="Kit Price p (USD)",
        yaxis_title="Monthly Dollars (USD)",
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True)

    st.markdown("### Compare Three Feasible Prices (Continuous vs. Integer Transaction Rounding)")
    c_p1, c_p2, c_p3 = st.columns(3)
    p_choices = [
        c_p1.number_input("Price Alternative 1 ($)", min_value=0.0, value=120.0),
        c_p2.number_input("Price Alternative 2 ($)", min_value=0.0, value=150.0),
        c_p3.number_input("Price Alternative 3 ($)", min_value=0.0, value=180.0),
    ]
    rows = []
    for px in p_choices:
        qx = max(0.0, 2 * d0 - (d0 / p0) * px)
        sx_c = min(float(cap), qx)
        sx_i = math.floor(sx_c)
        rows.append({
            "Price ($)": px,
            "Demand q(p)": round(qx, 2),
            "Continuous Sales s(p)": round(sx_c, 2),
            "Continuous Profit ($)": round(px * sx_c - (f_fixed + v_unit * sx_c), 2),
            "Integer Sold Kits": sx_i,
            "Integer Ledger Profit ($)": round(px * sx_i - (f_fixed + v_unit * sx_i), 2),
        })
    st.table(pd.DataFrame(rows))
    st.info(
        "**Transfer Check Prompt:** Predict how profit changes if price moves from $120 to $150 while capacity stays 30 kits, "
        "and explain why cash differs from profit when startup component stock is consumed without restocking."
    )

# --- TAB 4: FIXTURE & ACCEPTANCE TESTS ---
with tabs[3]:
    st.subheader("Stage 1 Acceptance & Fixture Verification (`monthly_fixture.csv`)")
    st.warning(
        "Fixture-test mode deliberately overrides capacity using supplied values to test the ledger. "
        "Do not mix fixture runs with normal operating runs."
    )

    fixture_csv = """month,requested,capacity_override,ad_cost
2027-01,40,30,0
2027-02,44,30,100
2027-03,36,22,0"""

    if st.button("Reset & Run Official ROB Monthly Fixture (2027-01 to 2027-03)"):
        test_state = default_state(state["team_id"])
        df_fix = pd.read_csv(StringIO(fixture_csv))
        for idx, row in df_fix.iterrows():
            res = compute_month_step(
                test_state,
                month_str=str(row["month"]),
                requested=int(row["requested"]),
                ad_cost=float(row["ad_cost"]),
                capacity_override=int(row["capacity_override"]),
            )
            apply_step(test_state, f"FIXTURE-{row['month']}", res)
        st.session_state.sim_state = test_state
        st.success("Fixture replay complete. Compare ledger results against handbook targets below.")
        st.rerun()

    expected_df = pd.DataFrame([
        {"Month": "2027-01", "Sold": 30, "Revenue": 3600, "Total Expense": 2550, "Profit": 1050, "Closing Cash": 6950, "End Stock": 70},
        {"Month": "2027-02", "Sold": 30, "Revenue": 3600, "Total Expense": 2650, "Profit": 950, "Closing Cash": 8800, "End Stock": 40},
        {"Month": "2027-03", "Sold": 22, "Revenue": 2640, "Total Expense": 2030, "Profit": 610, "Closing Cash": 10070, "End Stock": 18},
    ])
    st.markdown("**Handbook Expected Fixture Results (Page 80):**")
    st.table(expected_df)

# --- TAB 5: PERSISTENCE & ROADMAP ---
with tabs[4]:
    st.subheader("Durable Snapshot Export / Import (JSON)")
    st.download_button(
        "Export Approved Snapshot JSON",
        data=json.dumps(state, indent=2),
        file_name=f"{state['team_id']}_{state['snapshot_id']}_v{state['state_version']}.json",
        mime="application/json",
    )

    uploaded = st.file_uploader("Restore / Import Snapshot JSON", type=["json"])
    if uploaded is not None:
        try:
            incoming = json.load(uploaded)
            required = {"team_id", "pathway_id", "state_version", "cash", "stock_units", "ledger"}
            if not required.issubset(incoming.keys()):
                st.error(f"Rejected: missing required fields {required - set(incoming.keys())}.")
            elif incoming["team_id"] != state["team_id"]:
                st.error(f"Rejected: wrong team_id '{incoming['team_id']}' (expected '{state['team_id']}').")
            elif int(incoming["state_version"]) < int(state["state_version"]):
                st.warning(
                    f"Stale snapshot version v{incoming['state_version']} detected "
                    f"(current is v{state['state_version']}). Confirm intentional rollback before loading."
                )
                if st.button("Confirm Explicit Rollback Restore"):
                    st.session_state.sim_state = incoming
                    st.success("Snapshot restored.")
                    st.rerun()
            else:
                st.session_state.sim_state = incoming
                st.success(f"Restored {incoming['snapshot_id']} (v{incoming['state_version']}).")
                st.rerun()
        except Exception as exc:
            st.error(f"Invalid JSON snapshot: {exc}")

    st.subheader("Unimplemented Modules (Scheduled for Stages 2–4)")
    st.markdown(
        "- **Stage 2 (Not yet built):** AI Departmental Role Review Cards, Full 8-Report PDF Center, Costed Marketing Studio.\n"
        "- **Stage 3 (Not yet built):** Frozen-Snapshot Practice Assessments & Cross-Course Connections Panel.\n"
        "- **Stage 4 (Optional extension):** Fictional Demonstration Storefront."
    )
