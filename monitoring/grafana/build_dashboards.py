"""Generate the six section 7.6 dashboards for local Grafana (Prometheus data source).

    python monitoring/grafana/build_dashboards.py
Each dashboard has a time range and a service filter. Azure equivalents: monitoring/workbooks/*.json.
"""
import json
from pathlib import Path

OUT = Path(__file__).parent / "dashboards"
DS = {"type": "prometheus", "uid": "prometheus"}
SVC = 'service_name=~"$service"'
HIST = "histogram_quantile({q}, sum by (le{by}) (rate({m}_bucket{{{f}}}[5m])))"


def p(title, *targets, kind="timeseries", unit=None, w=12, h=8):
    panel = {"type": kind, "title": title, "datasource": DS, "gridPos": {"w": w, "h": h},
             "targets": [{"refId": chr(65 + i), "expr": e, "legendFormat": lg} for i, (e, lg) in enumerate(targets)]}
    if unit:
        panel["fieldConfig"] = {"defaults": {"unit": unit}}
    return panel


DASHBOARDS = {
    "01-platform-health": ("1. Platform and Service Health", [
        p("Service up (health probe)", ('probe_success{job="health-probes"}', "{{service}}"), kind="state-timeline", w=24),
        p("Request rate per service", (f"sum by (service_name) (rate(sh_http_requests_total{{{SVC}}}[5m]))", "{{service_name}}"), unit="reqps"),
        p("Failure rate per service (5xx)", (f'sum by (service_name) (rate(sh_http_requests_total{{status_class="5xx",{SVC}}}[5m])) / sum by (service_name) (rate(sh_http_requests_total{{{SVC}}}[5m]))', "{{service_name}}"), unit="percentunit"),
        p("p95 latency per service", (HIST.format(q=0.95, by=", service_name", m="sh_http_duration_ms_milliseconds", f=SVC), "{{service_name}}"), unit="ms"),
        p("Health probe duration", ('probe_duration_seconds{job="health-probes"}', "{{service}}"), unit="s"),
        p("SLO: gateway availability (30 d target 99.5 %)", ('avg_over_time(probe_success{service="gateway"}[$__range])', "availability"), kind="stat", unit="percentunit"),
        p("SLO: booking non-5xx (target 99 %)", ('1 - (sum(increase(sh_http_requests_total{service_name="appointment-service",status_class="5xx"}[$__range])) or vector(0)) / sum(increase(sh_http_requests_total{service_name="appointment-service"}[$__range]))', "success"), kind="stat", unit="percentunit"),
    ]),
    "02-api-dependency": ("2. API and Dependency Performance", [
        p("Top slow operations (p95)", (HIST.format(q=0.95, by=", service_name, route", m="sh_http_duration_ms_milliseconds", f=SVC), "{{service_name}} {{route}}"), unit="ms", w=24),
        p("Errors by operation and class", (f'sum by (route, status_class) (rate(sh_http_requests_total{{status_class=~"4xx|5xx",{SVC}}}[5m]))', "{{route}} {{status_class}}")),
        p("p50 latency per service", (HIST.format(q=0.5, by=", service_name", m="sh_http_duration_ms_milliseconds", f=SVC), "{{service_name}}"), unit="ms"),
    ]),
    "03-clinical-operations": ("3. Clinical Operations", [
        p("Appointments booked by channel", ("sum by (channel, department) (increase(sh_appointments_booked_total[1h]))", "{{channel}} {{department}}")),
        p("No-shows by department", ("sum by (department) (increase(sh_appointments_noshow_total[1d]))", "{{department}}")),
        p("OPD wait time p95 by department", (HIST.format(q=0.95, by=", department", m="sh_opd_wait_ms_milliseconds", f=""), "{{department}}"), unit="ms"),
        p("Lab turnaround p95", (HIST.format(q=0.95, by=", test_group", m="sh_lab_turnaround_ms_milliseconds", f=""), "{{test_group}}"), unit="ms"),
        p("Critical lab alerts by status", ("sum by (status) (increase(sh_lab_critical_alerts_total[1h]))", "{{status}}")),
        p("Bed occupancy by ward", ("max by (ward) (sh_beds_occupancy_ratio)", "{{ward}}"), unit="percentunit"),
        p("Stock alerts", ("sum by (category) (increase(sh_pharmacy_stock_low_total[1d]))", "{{category}}")),
        p("Prescriptions and invoices", ("sum(increase(sh_prescriptions_issued_total[1h]))", "prescriptions"), ("sum by (type) (increase(sh_invoices_generated_total[1h]))", "invoices {{type}}")),
    ]),
    "04-messaging-workflow": ("4. Messaging and Workflow", [
        p("Published vs consumed per event type", ("sum by (event_type) (rate(sh_events_published_total[5m]))", "pub {{event_type}}"), ("sum by (event_type) (rate(sh_events_consumed_total[5m]))", "con {{event_type}}"), w=24),
        p("Dead-lettered events", ("sum by (event_type, service_name) (increase(sh_events_dead_lettered_total[1h]))", "{{event_type}} {{service_name}}")),
        p("Event end-to-end latency p95", (HIST.format(q=0.95, by=", event_type", m="sh_events_latency_ms_milliseconds", f=""), "{{event_type}}"), unit="ms"),
        p("SLO: events without dead-letter (target 99.9 %)", ("1 - (sum(increase(sh_events_dead_lettered_total[$__range])) or vector(0)) / sum(increase(sh_events_consumed_total[$__range]))", "ok"), kind="stat", unit="percentunit"),
    ]),
    "05-agents-llm": ("5. Agents and LLM", [
        p("Runs by agent and status", ("sum by (agent, status) (increase(sh_agent_runs_total[1h]))", "{{agent}} {{status}}"), w=24),
        p("Agent duration p50 / p95", (HIST.format(q=0.5, by=", agent", m="sh_agent_duration_ms_milliseconds", f=""), "p50 {{agent}}"), (HIST.format(q=0.95, by=", agent", m="sh_agent_duration_ms_milliseconds", f=""), "p95 {{agent}}"), unit="ms"),
        p("Guardrail blocks by rule", ("sum by (agent, rule) (increase(sh_agent_guardrail_blocks_total[1h]))", "{{agent}} {{rule}}")),
        p("Approvals and wait", ("sum by (agent, outcome) (increase(sh_agent_approvals_total[1h]))", "{{agent}} {{outcome}}"), (HIST.format(q=0.95, by=", agent", m="sh_agent_approval_wait_ms_milliseconds", f=""), "wait p95 {{agent}}")),
        p("Tokens per agent and estimated cost (USD)", ("sum by (agent) (increase(sh_llm_tokens_total[1d]))", "tokens {{agent}}"), ("sum(increase(sh_llm_tokens_total[1d])) * 0.0000004", "cost USD/day")),
        p("Model errors (429, timeout, deployment)", ("sum by (code) (increase(sh_llm_errors_total[1h]))", "{{code}}")),
        p("RAG retrievals", ("sum by (agent) (increase(sh_rag_retrievals_total[1h]))", "{{agent}}")),
    ]),
    "06-security-audit": ("6. Security and Audit", [
        p("Failed logins and token errors / 403 by reason", (f"sum by (reason, service_name) (increase(sh_auth_failures_total{{{SVC}}}[1h]))", "{{reason}} {{service_name}}"), w=24),
        p("4xx by service", (f'sum by (service_name) (increase(sh_http_requests_total{{status_class="4xx",{SVC}}}[1h]))', "{{service_name}}")),
        p("Unusual access volume (5 min)", ("sum(increase(sh_auth_failures_total[5m]))", "failures / 5 min")),
    ]),
}

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    for slug, (title, panels) in DASHBOARDS.items():
        x = y = 0
        for i, panel in enumerate(panels, 1):
            panel["id"] = i
            w, h = panel["gridPos"]["w"], panel["gridPos"]["h"]
            if x + w > 24:
                x, y = 0, y + h
            panel["gridPos"].update(x=x, y=y)
            x += w
        dash = {"uid": f"sh-{slug}", "title": f"Smart Hospital - {title}", "schemaVersion": 39, "refresh": "30s",
                "time": {"from": "now-1h", "to": "now"}, "panels": panels, "tags": ["smart-hospital"],
                "templating": {"list": [{"name": "service", "type": "query", "datasource": DS, "includeAll": True,
                                         "multi": True, "allValue": ".*", "current": {"text": "All", "value": "$__all"},
                                         "query": "label_values(sh_http_requests_total, service_name)"}]}}
        (OUT / f"{slug}.json").write_text(json.dumps(dash, indent=1), encoding="utf-8")
        print(f"{slug}.json: {len(panels)} panels")
