"""Operations Agent (AG-7, L1 advisory): daily brief and surge warnings by
parallel fan-out to the operations tools. Every figure cites its query."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from agents.core.base import AgentResult, BaseAgent
from common.context import token_var

SOURCES = {"occupancy": "get_occupancy", "waits": "get_waiting_times", "stock": "get_stock_alerts",
           "lab": "get_lab_stats", "messaging": "get_messaging_stats"}


def build_brief(d: dict) -> tuple[list[dict], list[str]]:
    occ, waits, stock, lab = d["occupancy"], d["waits"], d["stock"], d["lab"]
    figures = [
        {"label": "Bed occupancy", "value": f"{occ['ratio']:.0%}", "source": occ["source"]},
        *[{"label": f"Occupancy {w}", "value": f"{v['ratio']:.0%}", "source": occ["source"]} for w, v in occ["wards"].items()],
        {"label": "Appointments today", "value": waits["booked_today"], "source": waits["source"]},
        {"label": "Patients waiting now", "value": waits["checked_in_waiting"], "source": waits["source"]},
        {"label": "No-show rate (30 days)", "value": f"{waits['noshow_rate_30d']:.0%}", "source": waits["source"]},
        {"label": "Expected no-shows today", "value": waits["expected_noshows_today"], "source": waits["source"]},
        {"label": "Pending lab orders", "value": lab["pending_orders"], "source": lab["source"]},
        {"label": "Open critical lab alerts", "value": lab["open_critical_alerts"], "source": lab["source"]},
        {"label": "Drugs below reorder level", "value": len(stock["below_reorder"]), "source": stock["source"]},
    ]
    dead = sum(r.get("dead_letter", 0) for r in d.get("messaging") or [])
    figures.append({"label": "Dead-lettered events", "value": dead, "source": "mcp:get_messaging_stats"})
    warnings = []
    if occ["ratio"] >= 0.85 or any(v["ratio"] >= 0.9 for v in occ["wards"].values()):
        warnings.append("SURGE: bed occupancy is high - prioritise planned discharges and prepare overflow beds.")
    for dept, w in waits["waiting_by_department"].items():
        if w["waiting"] >= 10 or w["longest_wait_min"] >= 60:
            warnings.append(f"SURGE: {dept.replace('_', ' ')} OPD has {w['waiting']} waiting (longest "
                            f"{w['longest_wait_min']} min) - consider adding a doctor or redirecting walk-ins.")
    if lab["open_critical_alerts"]:
        warnings.append(f"{lab['open_critical_alerts']} critical lab alert(s) not yet acknowledged.")
    if stock["below_reorder"]:
        warnings.append("Reorder: " + ", ".join(stock["below_reorder"]))
    if dead:
        warnings.append(f"{dead} dead-lettered event(s) - see the messaging dashboard and runbook.")
    return figures, warnings


class OperationsAgent(BaseAgent):
    name = "operations"
    description = "Daily operations brief, occupancy and no-show risk, surge warnings."
    autonomy = "L1 (advisory only)"
    skills = ["daily_brief", "surge_check"]

    def handle(self, req, caller, tools):
        token = token_var.get()

        def fetch(tool):
            token_var.set(token)
            return tools.call(tool)

        with ThreadPoolExecutor(max_workers=5) as pool:  # parallel fan-out
            futures = {k: pool.submit(fetch, t) for k, t in SOURCES.items()}
            data = {k: f.result() for k, f in futures.items()}
        figures, warnings = build_brief(data)
        lines = "; ".join(f"{f['label']}: {f['value']} [{f['source']}]" for f in figures)
        reply = f"Operations brief. {lines}." + (" Warnings: " + " ".join(warnings) if warnings else " No surge warnings.")
        return AgentResult(reply, data={"figures": figures, "warnings": warnings},
                           citations=sorted({f["source"] for f in figures}))
