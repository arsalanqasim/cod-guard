"""Build the self-contained, zero-CDN interactive COD-Guard commercial sandbox.

Reads ``reports/commercial-readiness/reliability_benchmark.json`` when present
and emits ``reports/commercial-readiness/sandbox.html``. When the benchmark JSON
has not been generated yet, an honest placeholder panel is rendered instead.
"""
from __future__ import annotations

import argparse
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BENCHMARK_JSON = ROOT / "reports" / "commercial-readiness" / "reliability_benchmark.json"
DEFAULT_OUTPUT_HTML = ROOT / "reports" / "commercial-readiness" / "sandbox.html"

BENCHMARK_SUMMARY = {
    "model_id": "cg-0328b4106253",
    "version": 1,
    "dataset_rows": 6000,
    "test_orders": 1184,
    "threshold": 0.50,
    "precision_pct": 71.85,
    "recall_pct": 40.77,
    "fpr_pct": 16.47,
    "fnr_pct": 59.23,
    "tp": 245,
    "fp": 96,
    "fn": 356,
    "tn": 487,
    "sha256_prefix": "b03474a56979d6f8",
}


def load_reliability_data(path: Path) -> dict[str, Any] | None:
    """Load reliability benchmark JSON if present and valid JSON."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _fmt_num(val: Any, decimals: int = 1) -> str:
    if isinstance(val, bool) or val is None:
        return "—"
    if isinstance(val, int):
        return f"{val:,}"
    if isinstance(val, float):
        return f"{val:,.{decimals}f}"
    return html.escape(str(val))


def _extract_runs(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize potential schema shapes emitted by benchmark_reliability.py."""
    raw_runs: list[tuple[str | None, dict[str, Any]]] = []
    for key in ("concurrency_results", "levels", "results", "runs", "benchmarks"):
        candidate = data.get(key)
        if isinstance(candidate, list):
            for item in candidate:
                if isinstance(item, dict):
                    raw_runs.append((None, item))
            if raw_runs:
                break
        elif isinstance(candidate, dict):
            for k, item in candidate.items():
                if isinstance(item, dict):
                    raw_runs.append((str(k), item))
            if raw_runs:
                break

    if not raw_runs:
        for k in ("1", "4", "8", "c1", "c4", "c8"):
            if isinstance(data.get(k), dict):
                raw_runs.append((k.lstrip("c"), data[k]))

    normalized: list[dict[str, Any]] = []
    for key_label, entry in raw_runs:
        latency = entry.get("latency_ms") if isinstance(entry.get("latency_ms"), dict) else {}
        conc = entry.get("concurrency", key_label)
        requests = (
            entry.get("requests")
            or entry.get("total_requests")
            or entry.get("request_count")
            or entry.get("count")
        )
        p50 = entry.get("p50_ms", latency.get("p50", entry.get("p50")))
        p95 = entry.get("p95_ms", latency.get("p95", entry.get("p95")))
        p99 = entry.get("p99_ms", latency.get("p99", entry.get("p99")))
        rps = (
            entry.get("throughput_rps")
            or entry.get("rps")
            or entry.get("requests_per_second")
            or entry.get("throughput")
        )
        errors = entry.get("errors", entry.get("error_count"))
        if errors is None:
            errors = int(entry.get("errors_5xx", 0)) + int(entry.get("unexpected_errors", 0))
        dup_sends = entry.get("duplicate_sends", data.get("duplicate_sends"))
        leaks = entry.get("cross_tenant_leaks", data.get("cross_tenant_leaks"))
        normalized.append(
            {
                "concurrency": conc,
                "requests": requests,
                "p50_ms": p50,
                "p95_ms": p95,
                "p99_ms": p99,
                "throughput_rps": rps,
                "errors": errors,
                "duplicate_sends": dup_sends,
                "cross_tenant_leaks": leaks,
            }
        )

    def _sort_key(row: dict[str, Any]) -> tuple[int, str]:
        try:
            return (0, f"{int(row['concurrency']):04d}")
        except (TypeError, ValueError):
            return (1, str(row["concurrency"]))

    normalized.sort(key=_sort_key)
    return normalized


def render_reliability_section(data: dict[str, Any] | None, source_path: Path) -> str:
    """Render HTML markup for Section 3 (Measured Concurrent Reliability)."""
    if data is None:
        rel_name = html.escape(source_path.name)
        return f"""
        <div class="placeholder-panel">
          <div class="placeholder-badge">Benchmark Pending</div>
          <h3>No <code>{rel_name}</code> found yet</h3>
          <p>
            This sandbox automatically embeds measured concurrency results when
            <code>reports/commercial-readiness/{rel_name}</code> is present.
            Run the benchmark script and rebuild this page to populate real
            p50 / p95 / p99 latency, throughput, duplicate-send, and
            cross-tenant isolation numbers.
          </p>
          <pre class="cmd-box">python scripts/benchmark_reliability.py
python scripts/build_cod_guard_sandbox.py</pre>
          <div class="kpi-grid kpi-grid-4 muted-grid">
            <div class="kpi-card">
              <div class="kpi-label">Concurrency Levels</div>
              <div class="kpi-value">1 / 4 / 8</div>
              <div class="kpi-sub">Awaiting JSON run</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">p50 / p95 / p99</div>
              <div class="kpi-value">—</div>
              <div class="kpi-sub">Not yet measured</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Duplicate Sends</div>
              <div class="kpi-value">—</div>
              <div class="kpi-sub">Verified after run</div>
            </div>
            <div class="kpi-card">
              <div class="kpi-label">Cross-Tenant Leaks</div>
              <div class="kpi-value">—</div>
              <div class="kpi-sub">Verified after run</div>
            </div>
          </div>
        </div>"""

    runs = _extract_runs(data)
    safety = data.get("safety") if isinstance(data.get("safety"), dict) else {}
    invariants = data.get("invariants") if isinstance(data.get("invariants"), dict) else {}

    dup_total = data.get(
        "duplicate_sends",
        safety.get("duplicate_sends", invariants.get("duplicate_sends")),
    )
    if dup_total is None and runs and all(r["duplicate_sends"] is not None for r in runs):
        dup_total = sum(int(r["duplicate_sends"]) for r in runs)

    leak_total = data.get(
        "cross_tenant_leaks",
        safety.get("cross_tenant_leaks", invariants.get("cross_tenant_leaks")),
    )
    if leak_total is None and runs and all(r["cross_tenant_leaks"] is not None for r in runs):
        leak_total = sum(int(r["cross_tenant_leaks"]) for r in runs)

    total_reqs = data.get("total_requests")
    if total_reqs is None and runs:
        vals = [int(r["requests"]) for r in runs if isinstance(r["requests"], (int, float))]
        total_reqs = sum(vals) if vals else None

    generated_at = data.get("generated_at") or data.get("timestamp") or "Timestamp not recorded"
    env_label = data.get("environment") or data.get("mode") or "Local in-process benchmark"
    dup_class = "status-ok" if dup_total == 0 else "status-warn"
    leak_class = "status-ok" if leak_total == 0 else "status-warn"

    rows_html = []
    for row in runs:
        rows_html.append(
            f"""
            <tr>
              <td class="mono"><strong>{html.escape(str(row['concurrency']))}</strong> worker(s)</td>
              <td class="mono num">{_fmt_num(row['requests'], 0)}</td>
              <td class="mono num">{_fmt_num(row['p50_ms'], 1)} ms</td>
              <td class="mono num">{_fmt_num(row['p95_ms'], 1)} ms</td>
              <td class="mono num">{_fmt_num(row['p99_ms'], 1)} ms</td>
              <td class="mono num">{_fmt_num(row['throughput_rps'], 1)} req/s</td>
              <td class="mono num">{_fmt_num(row['errors'], 0)}</td>
            </tr>"""
        )

    table_body = "\n".join(rows_html) if rows_html else (
        '<tr><td colspan="7" class="empty-row">JSON loaded, but no concurrency rows matched expected keys. '
        "See raw summary below.</td></tr>"
    )

    safe_json = html.escape(json.dumps(data, indent=2))
    gate = {True: "Passed", False: "Failed"}.get(data.get("invariants_passed"), "Unknown")
    return f"""
        <div class="meta-strip">
          <span><strong>Source:</strong> <code>reports/commercial-readiness/{html.escape(source_path.name)}</code></span>
          <span><strong>Environment:</strong> {html.escape(str(env_label))}</span>
          <span><strong>Reliability gate:</strong> {gate}</span>
          <span><strong>Recorded:</strong> {html.escape(str(generated_at))}</span>
        </div>
        <div class="kpi-grid kpi-grid-4">
          <div class="kpi-card">
            <div class="kpi-label">Total Requests</div>
            <div class="kpi-value mono">{_fmt_num(total_reqs, 0)}</div>
            <div class="kpi-sub">Across concurrency runs</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Duplicate Sends</div>
            <div class="kpi-value mono {dup_class}">{_fmt_num(dup_total, 0)}</div>
            <div class="kpi-sub">Target: 0 after contention retries</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Cross-Tenant Leaks</div>
            <div class="kpi-value mono {leak_class}">{_fmt_num(leak_total, 0)}</div>
            <div class="kpi-sub">Target: 0 across tenants</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Concurrency Levels</div>
            <div class="kpi-value mono">{len(runs) if runs else '—'}</div>
            <div class="kpi-sub">Measured sweep steps</div>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Concurrency</th>
                <th class="num">Requests</th>
                <th class="num">p50 Latency</th>
                <th class="num">p95 Latency</th>
                <th class="num">p99 Latency</th>
                <th class="num">Throughput</th>
                <th class="num">Errors</th>
              </tr>
            </thead>
            <tbody>{table_body}
            </tbody>
          </table>
        </div>
        <details class="raw-json">
          <summary>Inspect raw benchmark JSON</summary>
          <pre>{safe_json}</pre>
        </details>"""


def build_html(reliability_data: dict[str, Any] | None, benchmark_path: Path) -> str:
    """Return full self-contained HTML string for the interactive sandbox."""
    built_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    reliability_html = render_reliability_section(reliability_data, benchmark_path)
    bm = BENCHMARK_SUMMARY

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>COD-Guard — Interactive Commercial Sandbox</title>
  <style>
    :root {{
      --bg: #f6f4ef;
      --surface: #ffffff;
      --surface-alt: #f0ede6;
      --border: #dfd9cc;
      --border-strong: #c8c0af;
      --ink: #171a1f;
      --ink-muted: #555c68;
      --ink-soft: #737b88;
      --accent: #1d4ed8;
      --accent-bg: #eff6ff;
      --green: #146c43;
      --green-bg: #e7f5ee;
      --green-border: #a3d9bc;
      --amber: #9a5700;
      --amber-bg: #fef3dc;
      --amber-border: #f0c97a;
      --red: #a61b29;
      --red-bg: #fdecef;
      --red-border: #efb4bc;
      --radius: 12px;
      --radius-sm: 8px;
      --shadow: 0 1px 2px rgba(23, 26, 31, 0.05), 0 8px 24px rgba(23, 26, 31, 0.04);
      --sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
    }}
    * {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0;
      font-family: var(--sans);
      background: var(--bg);
      color: var(--ink);
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
    }}
    .wrap {{
      max-width: 1120px;
      margin: 0 auto;
      padding: 0 20px;
    }}
    .mono {{ font-family: var(--mono); font-variant-numeric: tabular-nums; }}
    .num {{ text-align: right; }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}

    header.site-header {{
      background: var(--surface);
      border-bottom: 1px solid var(--border);
      position: sticky;
      top: 0;
      z-index: 20;
    }}
    .header-inner {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 14px 0;
      flex-wrap: wrap;
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      letter-spacing: -0.02em;
      font-size: 1.05rem;
    }}
    .brand-mark {{
      width: 28px;
      height: 28px;
      border-radius: 7px;
      background: var(--ink);
      color: #fff;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-family: var(--mono);
      font-size: 0.78rem;
      font-weight: 700;
    }}
    nav.jump-nav {{
      display: flex;
      gap: 14px;
      flex-wrap: wrap;
      font-size: 0.87rem;
    }}
    nav.jump-nav a {{
      color: var(--ink-muted);
      font-weight: 500;
    }}
    nav.jump-nav a:hover {{ color: var(--ink); text-decoration: none; }}

    .hero {{
      padding: 40px 0 28px;
      border-bottom: 1px solid var(--border);
    }}
    .eyebrow {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-size: 0.76rem;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      font-weight: 700;
      color: var(--ink-muted);
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 4px 12px;
      margin-bottom: 14px;
    }}
    .hero h1 {{
      margin: 0 0 10px;
      font-size: clamp(1.75rem, 3.2vw, 2.45rem);
      letter-spacing: -0.03em;
      line-height: 1.15;
    }}
    .hero p {{
      margin: 0;
      max-width: 72ch;
      color: var(--ink-muted);
      font-size: 1rem;
    }}
    .disclosure-banner {{
      margin-top: 20px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 4px solid var(--ink);
      border-radius: var(--radius-sm);
      padding: 12px 16px;
      font-size: 0.88rem;
      color: var(--ink-muted);
    }}
    .disclosure-banner strong {{ color: var(--ink); }}

    .stat-strip {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
      gap: 12px;
      margin-top: 18px;
    }}
    .stat-pill {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-sm);
      padding: 12px 14px;
    }}
    .stat-pill .label {{
      font-size: 0.73rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--ink-soft);
      font-weight: 600;
    }}
    .stat-pill .val {{
      font-size: 1.25rem;
      font-weight: 700;
      font-family: var(--mono);
      margin-top: 2px;
    }}
    .stat-pill .sub {{
      font-size: 0.76rem;
      color: var(--ink-muted);
    }}

    section.module {{
      margin: 28px 0;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      box-shadow: var(--shadow);
      overflow: hidden;
    }}
    .module-head {{
      padding: 20px 24px 16px;
      border-bottom: 1px solid var(--border);
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 12px;
      flex-wrap: wrap;
    }}
    .module-head h2 {{
      margin: 4px 0 4px;
      font-size: 1.28rem;
      letter-spacing: -0.02em;
    }}
    .module-head p {{
      margin: 0;
      color: var(--ink-muted);
      font-size: 0.9rem;
      max-width: 68ch;
    }}
    .sec-num {{
      font-family: var(--mono);
      font-size: 0.76rem;
      font-weight: 700;
      color: var(--ink-soft);
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }}
    .badge {{
      display: inline-flex;
      align-items: center;
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 700;
      letter-spacing: 0.03em;
      white-space: nowrap;
      border: 1px solid var(--border-strong);
      background: var(--surface-alt);
      color: var(--ink-muted);
    }}
    .badge-sim {{
      background: var(--amber-bg);
      border-color: var(--amber-border);
      color: var(--amber);
    }}
    .badge-live {{
      background: var(--green-bg);
      border-color: var(--green-border);
      color: var(--green);
    }}
    .module-body {{ padding: 22px 24px 24px; }}

    .split {{
      display: grid;
      grid-template-columns: 1.15fr 0.85fr;
      gap: 24px;
      align-items: start;
    }}
    @media (max-width: 860px) {{
      .split {{ grid-template-columns: 1fr; }}
      .module-head, .module-body {{ padding: 16px; }}
    }}

    .preset-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 18px;
    }}
    button.chip {{
      appearance: none;
      border: 1px solid var(--border-strong);
      background: var(--bg);
      color: var(--ink);
      font-family: var(--sans);
      font-size: 0.81rem;
      font-weight: 500;
      padding: 6px 12px;
      border-radius: 999px;
      cursor: pointer;
      transition: background 0.15s, border-color 0.15s;
    }}
    button.chip:hover {{
      background: var(--surface-alt);
      border-color: var(--ink);
    }}
    button.chip.trap {{
      border-style: dashed;
      color: var(--amber);
      border-color: var(--amber-border);
      background: #fffcf5;
    }}
    button.chip.trap:hover {{
      background: var(--amber-bg);
    }}

    .control-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px 18px;
    }}
    @media (max-width: 560px) {{
      .control-grid {{ grid-template-columns: 1fr; }}
    }}
    .field {{ display: flex; flex-direction: column; gap: 5px; }}
    .field.full {{ grid-column: 1 / -1; }}
    .field label {{
      display: flex;
      justify-content: space-between;
      font-size: 0.82rem;
      font-weight: 600;
      color: var(--ink);
    }}
    .field label span.val {{
      font-family: var(--mono);
      color: var(--ink-muted);
      font-weight: 700;
    }}
    input[type="range"] {{
      width: 100%;
      accent-color: var(--ink);
      cursor: pointer;
    }}
    select, input[type="text"], textarea {{
      font-family: var(--sans);
      font-size: 0.9rem;
      padding: 9px 11px;
      border: 1px solid var(--border-strong);
      border-radius: var(--radius-sm);
      background: #fff;
      color: var(--ink);
      width: 100%;
    }}
    select:focus, input[type="text"]:focus, textarea:focus {{
      outline: 2px solid rgba(29, 78, 216, 0.25);
      border-color: var(--accent);
    }}
    .check-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 14px;
      margin-top: 6px;
    }}
    .check {{
      display: inline-flex;
      align-items: center;
      gap: 7px;
      font-size: 0.84rem;
      font-weight: 500;
      cursor: pointer;
      user-select: none;
    }}
    .check input {{ width: 16px; height: 16px; accent-color: var(--ink); }}

    .result-card {{
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px;
      background: var(--bg);
    }}
    .result-card.band-GREEN {{ background: var(--green-bg); border-color: var(--green-border); }}
    .result-card.band-AMBER {{ background: var(--amber-bg); border-color: var(--amber-border); }}
    .result-card.band-RED {{ background: var(--red-bg); border-color: var(--red-border); }}

    .band-top {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 10px;
      margin-bottom: 10px;
    }}
    .band-pill {{
      font-family: var(--mono);
      font-weight: 800;
      font-size: 0.95rem;
      letter-spacing: 0.04em;
    }}
    .band-GREEN .band-pill {{ color: var(--green); }}
    .band-AMBER .band-pill {{ color: var(--amber); }}
    .band-RED .band-pill {{ color: var(--red); }}

    .score-num {{
      font-family: var(--mono);
      font-size: 2rem;
      font-weight: 800;
      line-height: 1;
    }}
    .meter {{
      height: 10px;
      border-radius: 999px;
      background: rgba(23, 26, 31, 0.12);
      overflow: hidden;
      margin: 10px 0 14px;
    }}
    .meter-fill {{
      height: 100%;
      width: 0%;
      transition: width 0.2s ease, background 0.2s ease;
      background: var(--green);
    }}
    .action-box {{
      background: rgba(255, 255, 255, 0.8);
      border: 1px solid rgba(23, 26, 31, 0.1);
      border-radius: var(--radius-sm);
      padding: 10px 12px;
      margin-bottom: 12px;
      font-size: 0.86rem;
    }}
    .action-box strong {{ font-family: var(--mono); }}

    .factor-list {{
      list-style: none;
      margin: 0;
      padding: 0;
      display: flex;
      flex-direction: column;
      gap: 6px;
      font-size: 0.83rem;
    }}
    .factor-list li {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      padding: 6px 9px;
      background: rgba(255, 255, 255, 0.72);
      border-radius: 6px;
      border: 1px solid rgba(23, 26, 31, 0.08);
    }}
    .pts {{
      font-family: var(--mono);
      font-weight: 700;
      font-size: 0.8rem;
      white-space: nowrap;
    }}
    .pts.pos {{ color: var(--red); }}
    .pts.neg {{ color: var(--green); }}
    .pts.zero {{ color: var(--ink-soft); }}

    .footnote {{
      margin-top: 12px;
      font-size: 0.79rem;
      color: var(--ink-soft);
      line-height: 1.45;
    }}

    .parser-input-row {{
      display: flex;
      gap: 10px;
      margin: 12px 0;
    }}
    .parser-input-row input {{ flex: 1; font-size: 1rem; padding: 11px 13px; }}
    .parser-dir {{ font-size: 1.05rem; }}

    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }}
    .kpi-grid-4 {{ grid-template-columns: repeat(4, 1fr); }}
    @media (max-width: 780px) {{
      .kpi-grid-4 {{ grid-template-columns: repeat(2, 1fr); }}
    }}
    @media (max-width: 460px) {{
      .kpi-grid-4 {{ grid-template-columns: 1fr; }}
    }}
    .kpi-card {{
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: var(--radius-sm);
      padding: 14px;
    }}
    .kpi-label {{
      font-size: 0.74rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--ink-soft);
      font-weight: 700;
    }}
    .kpi-value {{
      font-size: 1.45rem;
      font-weight: 800;
      margin: 4px 0 2px;
    }}
    .kpi-sub {{
      font-size: 0.78rem;
      color: var(--ink-muted);
    }}
    .status-ok {{ color: var(--green); }}
    .status-warn {{ color: var(--red); }}

    .meta-strip {{
      display: flex;
      flex-wrap: wrap;
      gap: 14px 22px;
      font-size: 0.82rem;
      color: var(--ink-muted);
      margin-bottom: 14px;
      padding: 9px 12px;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: var(--radius-sm);
    }}
    .table-wrap {{
      overflow-x: auto;
      border: 1px solid var(--border);
      border-radius: var(--radius-sm);
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.87rem;
      background: #fff;
    }}
    th, td {{
      padding: 10px 12px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      white-space: nowrap;
    }}
    th {{
      background: var(--surface-alt);
      font-size: 0.76rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--ink-muted);
    }}
    tr:last-child td {{ border-bottom: none; }}
    .empty-row {{ text-align: center; color: var(--ink-soft); padding: 18px; }}

    .placeholder-panel {{
      border: 1px dashed var(--border-strong);
      border-radius: var(--radius);
      padding: 20px;
      background: var(--bg);
    }}
    .placeholder-panel h3 {{ margin: 8px 0 6px; font-size: 1.05rem; }}
    .placeholder-panel p {{ margin: 0 0 12px; font-size: 0.9rem; color: var(--ink-muted); }}
    .placeholder-badge {{
      display: inline-block;
      font-family: var(--mono);
      font-size: 0.72rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--amber);
      background: var(--amber-bg);
      border: 1px solid var(--amber-border);
      padding: 3px 9px;
      border-radius: 999px;
    }}
    .cmd-box {{
      margin: 0 0 16px;
      padding: 12px 14px;
      background: #1a1e24;
      color: #f3f4f6;
      border-radius: var(--radius-sm);
      font-family: var(--mono);
      font-size: 0.83rem;
      overflow-x: auto;
    }}
    .muted-grid .kpi-value {{ color: var(--ink-soft); }}

    details.raw-json {{
      margin-top: 14px;
      font-size: 0.83rem;
    }}
    details.raw-json summary {{
      cursor: pointer;
      font-weight: 600;
      color: var(--ink-muted);
    }}
    details.raw-json pre {{
      margin-top: 8px;
      padding: 12px;
      background: #1a1e24;
      color: #e5e7eb;
      border-radius: var(--radius-sm);
      overflow-x: auto;
      font-family: var(--mono);
      font-size: 0.76rem;
      max-height: 260px;
    }}

    .stack-bar {{
      display: flex;
      height: 18px;
      border-radius: 999px;
      overflow: hidden;
      background: var(--surface-alt);
      border: 1px solid var(--border);
      margin: 12px 0 10px;
    }}
    .seg-infra {{ background: #334155; }}
    .seg-wa {{ background: #0f766e; }}
    .seg-voice {{ background: #b45309; }}
    .seg-support {{ background: #64748b; }}
    .legend {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px 18px;
      font-size: 0.8rem;
      color: var(--ink-muted);
    }}
    .legend-dot {{
      display: inline-block;
      width: 10px;
      height: 10px;
      border-radius: 3px;
      margin-right: 5px;
      vertical-align: -1px;
    }}

    footer.site-footer {{
      padding: 24px 0 42px;
      color: var(--ink-soft);
      font-size: 0.82rem;
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
    }}
    code {{
      font-family: var(--mono);
      font-size: 0.85em;
      background: var(--surface-alt);
      padding: 1px 5px;
      border-radius: 4px;
    }}
  </style>
</head>
<body>
  <header class="site-header">
    <div class="wrap header-inner">
      <div class="brand">
        <span class="brand-mark">CG</span>
        <span>COD-Guard Commercial Sandbox</span>
      </div>
      <nav class="jump-nav">
        <a href="#risk-sim">1. Risk Simulator</a>
        <a href="#reply-parser">2. Reply Parser</a>
        <a href="#reliability">3. Load Benchmark</a>
        <a href="#cost-calc">4. Cost &amp; Break-Even</a>
      </nav>
    </div>
  </header>

  <main class="wrap">
    <section class="hero">
      <div class="eyebrow">Self-Contained · Zero External CDNs · Built {html.escape(built_at)}</div>
      <h1>Pre-Dispatch Intelligence for Pakistani Cash-on-Delivery</h1>
      <p>
        Explore how COD-Guard scores pre-dispatch refusal risk, protects ambiguous Roman Urdu and Urdu
        replies from unsafe auto-dispatch, verifies concurrent reliability invariants, and models
        operating cost break-even scenarios.
      </p>
      <div class="disclosure-banner">
        <strong>Transparency notice:</strong> Risk scoring and reply parsing below run locally in your
        browser for interactive exploration. Published ML accuracy comes from a hash-locked
        <strong>synthetic</strong> dataset (<code>{bm["model_id"]}</code>, SHA-256
        <code>{bm["sha256_prefix"]}…</code>). Cost projections are modeled planning scenarios — no
        live merchant savings or real-world fraud detection are claimed prior to seller pilots.
      </div>
      <div class="stat-strip">
        <div class="stat-pill">
          <div class="label">Held-Out Synthetic Test</div>
          <div class="val">{bm["test_orders"]:,}</div>
          <div class="sub">orders (6,000 generated)</div>
        </div>
        <div class="stat-pill">
          <div class="label">Precision / Recall</div>
          <div class="val">{bm["precision_pct"]:.2f}% / {bm["recall_pct"]:.2f}%</div>
          <div class="sub">AMBER/RED pre-reply flag</div>
        </div>
        <div class="stat-pill">
          <div class="label">FPR / FNR</div>
          <div class="val">{bm["fpr_pct"]:.2f}% / {bm["fnr_pct"]:.2f}%</div>
          <div class="sub">TP {bm["tp"]} · FP {bm["fp"]} · FN {bm["fn"]} · TN {bm["tn"]}</div>
        </div>
        <div class="stat-pill">
          <div class="label">Meta PK Utility Rate</div>
          <div class="val">PKR 4.15</div>
          <div class="sub">$0.0150/msg (Oct 2026 est.)</div>
        </div>
      </div>
    </section>

    <!-- SECTION 1: RISK SIMULATOR -->
    <section id="risk-sim" class="module">
      <div class="module-head">
        <div>
          <div class="sec-num">Section 01 · Pre-Dispatch Decision Gate</div>
          <h2>Interactive COD Risk &amp; Decision Simulator</h2>
          <p>
            Mirrors the two-signal-group policy in <code>backend/app/risk_engine.py</code>. With complete
            features, a single weak signal alone cannot stop dispatch; two distinct adverse groups route
            the order to buyer verification rather than blind cancellation.
          </p>
        </div>
        <span class="badge badge-sim">Client-Side Sandbox Simulation</span>
      </div>
      <div class="module-body">
        <div class="preset-row" aria-label="Order presets">
          <button type="button" class="chip" data-preset="repeat_lahore">Repeat Lahore Buyer</button>
          <button type="button" class="chip" data-preset="karachi_high">High-Value Karachi (No Landmark)</button>
          <button type="button" class="chip" data-preset="velocity_burst">3+ Velocity Burst (Peshawar)</button>
          <button type="button" class="chip" data-preset="first_time_isb">First-Time Islamabad</button>
          <button type="button" class="chip" data-preset="refusal_history">Prior Refusals + Short Addr</button>
        </div>

        <div class="split">
          <div class="control-grid">
            <div class="field">
              <label for="sim-amount">Order Amount (PKR) <span class="val" id="val-amount">3,500</span></label>
              <input id="sim-amount" type="range" min="500" max="60000" step="500" value="3500">
            </div>
            <div class="field">
              <label for="sim-city-tier">City Context (display only)</label>
              <select id="sim-city-tier">
                <option value="tier1">Tier 1 Metro (Karachi, Lahore, Islamabad)</option>
                <option value="tier2">Tier 2 Industrial (Faisalabad, Multan, Sialkot)</option>
                <option value="tier3">Tier 3 Regional (Peshawar, Quetta, Hyderabad)</option>
              </select>
            </div>
            <div class="field">
              <label for="sim-words">Address Words <span class="val" id="val-words">9 words</span></label>
              <input id="sim-words" type="range" min="1" max="20" step="1" value="9">
            </div>
            <div class="field">
              <label for="sim-velocity">24h Phone Velocity <span class="val" id="val-velocity">1 order</span></label>
              <input id="sim-velocity" type="range" min="1" max="5" step="1" value="1">
            </div>
            <div class="field">
              <label for="sim-delivered">Past Delivered Orders <span class="val" id="val-delivered">0</span></label>
              <input id="sim-delivered" type="range" min="0" max="6" step="1" value="0">
            </div>
            <div class="field">
              <label for="sim-refusals">Customer Past Refusals <span class="val" id="val-refusals">0</span></label>
              <input id="sim-refusals" type="range" min="0" max="4" step="1" value="0">
            </div>
            <div class="field">
              <label for="sim-hour">Order Hour (PKT) <span class="val" id="val-hour">14:00</span></label>
              <input id="sim-hour" type="range" min="0" max="23" step="1" value="14">
            </div>
            <div class="field full">
              <div class="check-row">
                <label class="check"><input id="sim-landmark" type="checkbox" checked> Landmark present</label>
                <label class="check"><input id="sim-repeat" type="checkbox"> Repeat customer</label>
                <label class="check"><input id="sim-phone-valid" type="checkbox" checked> Valid +92 / 03xx phone</label>
                <label class="check"><input id="sim-fraud-flag" type="checkbox"> Phone linked to past failed COD</label>
              </div>
            </div>
          </div>

          <div id="sim-result" class="result-card band-GREEN" aria-live="polite">
            <div class="band-top">
              <div>
                <div class="band-pill" id="sim-band">GREEN</div>
                <div style="font-size:0.8rem;color:var(--ink-muted);" id="sim-groups">0 adverse signal groups</div>
              </div>
              <div class="score-num" id="sim-score">0</div>
            </div>
            <div class="meter"><div class="meter-fill" id="sim-meter"></div></div>
            <div class="action-box">
              Recommended action: <strong id="sim-action">SHIP</strong><br>
              <span id="sim-why" style="color:var(--ink-muted);"></span>
            </div>
            <ul class="factor-list" id="sim-factors"></ul>
          </div>
        </div>
        <p class="footnote">
          Note: <code>backend/app/risk_engine.py</code> does not penalize cities directly — the City Context
          dropdown is shown strictly for Pakistani COD preset realism. All served policy signals (address
          words/landmark share one <code>address</code> group) match the repository source.
        </p>
      </div>
    </section>

    <!-- SECTION 2: MULTILINGUAL REPLY PARSER -->
    <section id="reply-parser" class="module">
      <div class="module-head">
        <div>
          <div class="sec-num">Section 02 · Multilingual Safety Guardrails</div>
          <h2>Interactive Multilingual Reply Parser</h2>
          <p>
            Tests English, Roman Urdu, and Urdu script buyer replies. Only unambiguous whole-order
            confirmations or cancellations commit automatically; scoped, conditional, time-bound, or
            negated replies route safely to human review (<code>NEEDS_REVIEW</code>).
          </p>
        </div>
        <span class="badge badge-sim">Client-Side Sandbox Simulation</span>
      </div>
      <div class="module-body">
        <div class="preset-row" aria-label="Reply examples">
          <button type="button" class="chip" data-reply="Confirm">Confirm</button>
          <button type="button" class="chip" data-reply="Haan bhej dein">Haan bhej dein</button>
          <button type="button" class="chip" data-reply="بھیج دیں">بھیج دیں</button>
          <button type="button" class="chip" data-reply="Cancel kr do">Cancel kr do</button>
          <button type="button" class="chip" data-reply="آرڈر کینسل کریں">آرڈر کینسل کریں</button>
          <button type="button" class="chip trap" data-reply="Confirm without the blue shirt">Confirm without the blue shirt</button>
          <button type="button" class="chip trap" data-reply="Cancel after 5pm">Cancel after 5pm</button>
          <button type="button" class="chip trap" data-reply="Confirm nahi, ruko">Confirm nahi, ruko</button>
          <button type="button" class="chip trap" data-reply="No cancel">No cancel</button>
          <button type="button" class="chip trap" data-reply="Address change karna hai">Address change karna hai</button>
        </div>

        <div class="parser-input-row">
          <input id="reply-input" class="parser-dir" type="text" dir="auto"
                 value="Confirm without the blue shirt"
                 placeholder="Type English, Roman Urdu, or Urdu reply…">
        </div>

        <div id="reply-result" class="result-card band-AMBER" aria-live="polite">
          <div class="band-top">
            <div>
              <div class="band-pill" id="reply-intent">NEEDS_REVIEW</div>
              <div style="font-size:0.82rem;color:var(--ink-muted);" id="reply-match-type">Human review guard</div>
            </div>
            <div class="action-box" style="margin:0;padding:7px 12px;">
              Decision: <strong id="reply-decision">HUMAN_REVIEW</strong>
            </div>
          </div>
          <p id="reply-reason" style="margin:6px 0 10px;font-size:0.89rem;"></p>
          <div style="font-size:0.8rem;color:var(--ink-muted);">
            Normalized form: <code id="reply-normalized"></code>
          </div>
        </div>
        <p class="footnote">
          Production note: <code>backend/app/verification.py</code> uses an even stricter exact allowlist
          of whole-order phrases and defaults every unrecognized message to <code>UNCLEAR</code>.
          This sandbox also highlights Roman Urdu whole-order shorthand (e.g., <em>"Haan bhej dein"</em>,
          <em>"Cancel kr do"</em>) alongside scoped/conditional traps so reviewers can inspect boundary behavior.
        </p>
      </div>
    </section>

    <!-- SECTION 3: MEASURED RELIABILITY BENCHMARK -->
    <section id="reliability" class="module">
      <div class="module-head">
        <div>
          <div class="sec-num">Section 03 · Concurrency &amp; Safety Invariants</div>
          <h2>Measured Concurrent Reliability &amp; Load Results</h2>
          <p>
            Automatically populated from <code>reports/commercial-readiness/reliability_benchmark.json</code>
            at build time, covering concurrency levels 1 / 4 / 8, latency percentiles, throughput,
            duplicate-send prevention, and tenant isolation.
          </p>
        </div>
        <span class="badge badge-live">{"Embedded JSON" if reliability_data else "Awaiting Benchmark Run"}</span>
      </div>
      <div class="module-body">
        {reliability_html}
      </div>
    </section>

    <!-- SECTION 4: OPERATING COST & BREAK-EVEN CALCULATOR -->
    <section id="cost-calc" class="module">
      <div class="module-head">
        <div>
          <div class="sec-num">Section 04 · Unit Economics Explorer</div>
          <h2>Interactive Operating Cost &amp; Break-Even Calculator</h2>
          <p>
            Models monthly PKR cost and required RTO reduction to break even using Meta Pakistan Utility
            template pricing (~PKR 4.15/msg at ~PKR 276.7/USD, Oct 2026) and estimated infrastructure tiers
            from <code>docs/OPERATING_COST_MODEL.md</code>.
          </p>
        </div>
        <span class="badge badge-sim">Modeled Scenario — Not Invoices</span>
      </div>
      <div class="module-body">
        <div class="preset-row" aria-label="Volume presets">
          <button type="button" class="chip" data-cost-preset="1k">1,000 orders (Pilot)</button>
          <button type="button" class="chip" data-cost-preset="10k">10,000 orders (Multi-Tenant Std)</button>
          <button type="button" class="chip" data-cost-preset="50k">50,000 orders (High Volume)</button>
          <button type="button" class="chip trap" data-cost-preset="3msg">3× Utility Sequence (PKR 12.45)</button>
        </div>

        <div class="control-grid" style="margin-bottom:20px;">
          <div class="field">
            <label for="cost-orders">Monthly COD Orders <span class="val" id="val-cost-orders">10,000</span></label>
            <input id="cost-orders" type="range" min="1000" max="100000" step="1000" value="10000">
          </div>
          <div class="field">
            <label for="cost-rto">Baseline RTO % <span class="val" id="val-cost-rto">25%</span></label>
            <input id="cost-rto" type="range" min="5" max="50" step="1" value="25">
          </div>
          <div class="field">
            <label for="cost-fee">Two-Way Courier Fee (PKR) <span class="val" id="val-cost-fee">PKR 475</span></label>
            <input id="cost-fee" type="range" min="250" max="800" step="25" value="475">
          </div>
          <div class="field">
            <label for="cost-wa">WhatsApp Cost / Verified Order (PKR) <span class="val" id="val-cost-wa">PKR 4.15</span></label>
            <input id="cost-wa" type="range" min="0" max="50" step="0.05" value="4.15">
          </div>
          <div class="field">
            <label for="cost-vrate">% Orders Verified <span class="val" id="val-cost-vrate">50%</span></label>
            <input id="cost-vrate" type="range" min="0" max="100" step="5" value="50">
          </div>
          <div class="field">
            <label for="cost-tier">Hosting Tier (est. USD → PKR 276.7)</label>
            <select id="cost-tier">
              <option value="tierA">Tier A · Single-Host SQLite Pilot (PKR 9,685 infra)</option>
              <option value="tierB" selected>Tier B · Multi-Tenant PG17 + Redis (PKR 55,345 infra)</option>
              <option value="tierC">Tier C · High-Volume HA PG17 + Workers (PKR 136,960 infra)</option>
            </select>
          </div>
          <div class="field full">
            <div class="check-row">
              <label class="check">
                <input id="cost-include-support" type="checkbox" checked>
                Include estimated support &amp; onboarding overhead (PKR 15k / 45k / 120k)
              </label>
              <label class="check">
                <input id="cost-include-voice" type="checkbox" checked>
                Include estimated offline Urdu voice CPU (12% voice share × PKR 1.00)
              </label>
            </div>
          </div>
        </div>

        <div class="kpi-grid kpi-grid-4">
          <div class="kpi-card">
            <div class="kpi-label">Total Monthly Cost</div>
            <div class="kpi-value mono" id="out-total-pkr">PKR 0</div>
            <div class="kpi-sub" id="out-verified-count">0 orders verified</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Cost per Order</div>
            <div class="kpi-value mono" id="out-per-order">PKR 0.00</div>
            <div class="kpi-sub">All-in modeled unit cost</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Break-Even RTO Drop</div>
            <div class="kpi-value mono" id="out-be-pp">0.00 pp</div>
            <div class="kpi-sub" id="out-be-parcels">0 fewer RTOs / mo</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">Baseline RTO Loss / Mo</div>
            <div class="kpi-value mono" id="out-baseline-loss">PKR 0</div>
            <div class="kpi-sub" id="out-be-share">0% of baseline RTOs</div>
          </div>
        </div>

        <div class="stack-bar" aria-label="Cost breakdown bar">
          <div class="seg-infra" id="bar-infra" style="width:25%"></div>
          <div class="seg-wa" id="bar-wa" style="width:25%"></div>
          <div class="seg-voice" id="bar-voice" style="width:5%"></div>
          <div class="seg-support" id="bar-support" style="width:45%"></div>
        </div>
        <div class="legend">
          <span><span class="legend-dot seg-infra"></span>Infra: <strong class="mono" id="leg-infra">PKR 0</strong></span>
          <span><span class="legend-dot seg-wa"></span>WhatsApp: <strong class="mono" id="leg-wa">PKR 0</strong></span>
          <span><span class="legend-dot seg-voice"></span>Voice Est.: <strong class="mono" id="leg-voice">PKR 0</strong></span>
          <span><span class="legend-dot seg-support"></span>Support Est.: <strong class="mono" id="leg-support">PKR 0</strong></span>
        </div>

        <p class="footnote">
          Formula: <code>Break-even pp = (Cost per Order / Two-Way Courier Fee) × 100</code>.
          Consistent with <code>docs/COST_SENSITIVITY.md</code>, low Utility messaging cost (~PKR 4.15)
          means selective ML triage matters primarily for managing buyer drop-off friction, dispatch
          delay, and staff/IVR effort — not saving WhatsApp message fees alone.
        </p>
      </div>
    </section>
  </main>

  <footer class="wrap site-footer">
    <div>COD-Guard · Synthetic benchmark &amp; modeled scenario sandbox</div>
    <div>See <code>docs/BENCHMARK.md</code>, <code>docs/OPERATING_COST_MODEL.md</code>, <code>docs/OPERATOR_RUNBOOK.md</code>, and <code>docs/ENGINEERING_CASE_STUDY.md</code></div>
  </footer>

  <script>
    (function () {{
      "use strict";

      function fmtPKR(n) {{
        return "PKR " + Math.round(n).toLocaleString("en-PK");
      }}

      // --- SECTION 1: RISK SIMULATOR (mirrors backend/app/risk_engine.py) ---
      var PRESETS = {{
        repeat_lahore: {{ amount: 3200, tier: "tier1", words: 12, velocity: 1, delivered: 4, refusals: 0, hour: 15, landmark: true, repeat: true, valid: true, fraud: false }},
        karachi_high: {{ amount: 26500, tier: "tier1", words: 4, velocity: 1, delivered: 0, refusals: 0, hour: 2, landmark: false, repeat: false, valid: true, fraud: false }},
        velocity_burst: {{ amount: 8500, tier: "tier3", words: 6, velocity: 4, delivered: 0, refusals: 1, hour: 3, landmark: false, repeat: false, valid: true, fraud: true }},
        first_time_isb: {{ amount: 4800, tier: "tier1", words: 8, velocity: 1, delivered: 0, refusals: 0, hour: 19, landmark: true, repeat: false, valid: true, fraud: false }},
        refusal_history: {{ amount: 6200, tier: "tier2", words: 3, velocity: 2, delivered: 0, refusals: 2, hour: 12, landmark: false, repeat: true, valid: true, fraud: false }}
      }};

      var simEls = {{
        amount: document.getElementById("sim-amount"),
        tier: document.getElementById("sim-city-tier"),
        words: document.getElementById("sim-words"),
        velocity: document.getElementById("sim-velocity"),
        delivered: document.getElementById("sim-delivered"),
        refusals: document.getElementById("sim-refusals"),
        hour: document.getElementById("sim-hour"),
        landmark: document.getElementById("sim-landmark"),
        repeat: document.getElementById("sim-repeat"),
        valid: document.getElementById("sim-phone-valid"),
        fraud: document.getElementById("sim-fraud-flag")
      }};

      function updateRiskSim() {{
        var amount = Number(simEls.amount.value);
        var words = Number(simEls.words.value);
        var velocity = Number(simEls.velocity.value);
        var delivered = Number(simEls.delivered.value);
        var refusals = Number(simEls.refusals.value);
        var hour = Number(simEls.hour.value);
        var landmark = simEls.landmark.checked;
        var isRepeat = simEls.repeat.checked;
        var phoneValid = simEls.valid.checked;
        var fraudFlag = simEls.fraud.checked;

        document.getElementById("val-amount").textContent = amount.toLocaleString("en-PK");
        document.getElementById("val-words").textContent = words + (words === 1 ? " word" : " words");
        document.getElementById("val-velocity").textContent = velocity + (velocity === 1 ? " order" : " orders");
        document.getElementById("val-delivered").textContent = String(delivered);
        document.getElementById("val-refusals").textContent = String(refusals);
        document.getElementById("val-hour").textContent = String(hour).padStart(2, "0") + ":00";

        var signals = [];
        function add(group, pts, reason) {{
          signals.push({{ group: group, pts: pts, reason: reason }});
        }}

        if (fraudFlag) add("fraud_history", 35, "Phone linked to a previous failed COD order");
        if (velocity >= 3) add("velocity", 20, "Same phone placed 3+ orders in 24 hours");
        else if (velocity === 2) add("velocity", 10, "Same phone placed 2 orders in 24 hours");
        if (!phoneValid) add("phone_format", 25, "Phone number looks invalid");
        if (refusals >= 2) add("refusal_history", 25, "Customer refused 2+ deliveries before");
        else if (refusals === 1) add("refusal_history", 10, "Customer refused a delivery before");
        if (words < 5) add("address", 15, "Address is very short / incomplete (<5 words)");
        if (!landmark) add("address", 5, "Address has no landmark");
        if (amount > 20000) add("amount", 10, "COD value exceeds PKR 20,000");
        if (hour <= 4) add("time", 5, "Order placed at 0–4 AM");
        if (delivered >= 3) add("good_history", -20, "3+ successful deliveries reduce risk");
        else if (delivered >= 1) add("good_history", -10, "Past successful delivery reduces risk");

        var rawSum = signals.reduce(function (acc, s) {{ return acc + s.pts; }}, 0);
        var score = Math.max(0, Math.min(100, rawSum));
        var adverseGroups = {{}};
        signals.forEach(function (s) {{
          if (s.pts > 0) adverseGroups[s.group] = true;
        }});
        var groupCount = Object.keys(adverseGroups).length;

        var zone = score >= 55 ? "RED" : (score >= 25 ? "AMBER" : "GREEN");
        var downgraded = false;
        if (groupCount < 2) {{
          if (zone !== "GREEN") downgraded = true;
          zone = "GREEN";
        }}

        var card = document.getElementById("sim-result");
        card.className = "result-card band-" + zone;
        document.getElementById("sim-band").textContent = zone;
        document.getElementById("sim-score").textContent = String(score);
        document.getElementById("sim-groups").textContent =
          groupCount + " distinct adverse signal group" + (groupCount === 1 ? "" : "s") +
          (isRepeat ? " · repeat customer" : " · new customer");

        var meter = document.getElementById("sim-meter");
        meter.style.width = score + "%";
        meter.style.background = zone === "RED" ? "var(--red)" : (zone === "AMBER" ? "var(--amber)" : "var(--green)");

        var actionEl = document.getElementById("sim-action");
        var whyEl = document.getElementById("sim-why");
        if (zone === "GREEN") {{
          actionEl.textContent = "SHIP";
          whyEl.textContent = downgraded
            ? "Score reached threshold, but fewer than 2 distinct adverse groups — kept GREEN under two-signal policy."
            : (groupCount === 1
                ? "Single adverse signal alone cannot stop dispatch; optional confirmation remains available."
                : "Low pre-dispatch refusal risk. Ready for dispatch without buyer friction.");
        }} else if (zone === "AMBER") {{
          actionEl.textContent = "VERIFY_FIRST";
          whyEl.textContent = "Moderate risk across 2+ signal groups. Send WhatsApp verification instead of blind cancellation.";
        }} else {{
          actionEl.textContent = "VERIFY_FIRST (Hold if unanswered)";
          whyEl.textContent = "High risk across multiple signal groups. Require explicit buyer confirmation before dispatch.";
        }}

        var list = document.getElementById("sim-factors");
        list.innerHTML = "";
        if (signals.length === 0) {{
          var li = document.createElement("li");
          li.innerHTML = "<span>No adverse signals triggered</span><span class='pts zero'>0 pts</span>";
          list.appendChild(li);
        }} else {{
          signals.forEach(function (s) {{
            var li = document.createElement("li");
            var txt = document.createElement("span");
            txt.textContent = s.reason + " [" + s.group + "]";
            var pts = document.createElement("span");
            pts.className = "pts " + (s.pts > 0 ? "pos" : "neg");
            pts.textContent = (s.pts > 0 ? "+" : "") + s.pts + " pts";
            li.appendChild(txt);
            li.appendChild(pts);
            list.appendChild(li);
          }});
        }}
      }}

      Object.keys(simEls).forEach(function (k) {{
        simEls[k].addEventListener("input", updateRiskSim);
        simEls[k].addEventListener("change", updateRiskSim);
      }});

      document.querySelectorAll("[data-preset]").forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          var p = PRESETS[btn.getAttribute("data-preset")];
          if (!p) return;
          simEls.amount.value = p.amount;
          simEls.tier.value = p.tier;
          simEls.words.value = p.words;
          simEls.velocity.value = p.velocity;
          simEls.delivered.value = p.delivered;
          simEls.refusals.value = p.refusals;
          simEls.hour.value = p.hour;
          simEls.landmark.checked = p.landmark;
          simEls.repeat.checked = p.repeat;
          simEls.valid.checked = p.valid;
          simEls.fraud.checked = p.fraud;
          updateRiskSim();
        }});
      }});
      updateRiskSim();

      // --- SECTION 2: MULTILINGUAL REPLY PARSER ---
      var CONFIRM_EXACT = new Set([
        "yes", "confirm", "yes confirm", "confirmed", "i confirm",
        "i confirm the order", "confirm my order", "confirm the order", "confirm this order",
        "send it", "send my order", "send the order", "please send it", "please send my order",
        "yes send it", "yes send the order", "don't cancel please send my order",
        "no problem yes confirm", "no problems send it",
        "haan", "han", "ji haan", "ji theek hai", "bhej dein", "bhej den",
        "order confirm hai", "ji theek hai bhej dein", "cancel mat karna bhej dein",
        "ہاں", "جی ہاں", "جی ٹھیک ہے", "آرڈر کنفرم ہے", "بھیج دیں", "بھیجیں",
        "کینسل مت کریں بھیج دیں", "کوئی مسئلہ نہیں بھیج دیں"
      ]);
      var CONFIRM_SHORTHAND = new Set([
        "haan bhej dein", "han bhej dein", "haan bhej den", "ji bhej dein",
        "ok confirm", "ok bhej dein", "confirm kr do", "confirm kar do"
      ]);
      var DENY_EXACT = new Set([
        "no", "cancel", "no cancel", "cancel it", "cancel my order", "cancel the order",
        "please cancel it", "please cancel my order", "please cancel the order",
        "no cancel the order", "not my order", "no i didn't order this",
        "i did not place this order", "don't send it", "no don't send it",
        "do not send it", "please do not send it", "please do not confirm",
        "nahi", "nahin", "nhi", "ji nahi", "ji nahin", "ji theek nhi hai",
        "nahi mera order nahi hai", "confirm nahi karna", "bhejna nahi",
        "نہیں", "جی نہیں", "مت بھیجیں", "یہ آرڈر میرا نہیں ہے", "کنفرم نہیں کرنا",
        "آرڈر کینسل کریں", "میرا آرڈر منسوخ کریں"
      ]);
      var DENY_SHORTHAND = new Set([
        "cancel kr do", "cancel kar do", "cancel kar dein", "cancel kr dein",
        "order cancel kr do", "order cancel kar do", "nahi chahiye"
      ]);

      function normalizeReply(raw) {{
        var s = String(raw || "").normalize("NFKC").toLowerCase();
        s = s.replace(/[\\u2019]/g, "'")
             .replace(/[\\u064a\\u0649]/g, "ی")
             .replace(/[\\u0643]/g, "ک")
             .replace(/[,،]/g, " ");
        s = s.replace(/[\\u064b-\\u065f\\u0670\\u0300-\\u036f]/g, "");
        return s.trim().replace(/\\s+/g, " ").replace(/[.!۔]+$/g, "").trim();
      }}

      function classifyReply(raw) {{
        var norm = normalizeReply(raw);
        if (!norm) {{
          return {{ intent: "NEEDS_REVIEW", decision: "HUMAN_REVIEW", band: "AMBER", type: "Empty input", reason: "No reply text provided — keep prior decision pending review.", norm: "—" }};
        }}
        if (norm === "no cancel") {{
          return {{ intent: "NEEDS_REVIEW", decision: "HUMAN_REVIEW", band: "AMBER", type: "Explicit ambiguity guard (buyer_intent.py)", reason: "\"No cancel\" is ambiguous in English (\"no, cancel\" vs \"don't cancel\"). Always routed to human review.", norm: norm }};
        }}
        if (CONFIRM_EXACT.has(norm)) {{
          return {{ intent: "CONFIRM", decision: "SHIP", band: "GREEN", type: "Exact policy match (verification.py)", reason: "Unambiguous whole-order confirmation tied to the order prompt.", norm: norm }};
        }}
        if (DENY_EXACT.has(norm)) {{
          return {{ intent: "DENY", decision: "HOLD_CANCEL", band: "RED", type: "Exact policy match (verification.py)", reason: "Unambiguous whole-order denial or cancellation.", norm: norm }};
        }}
        // Scoped / conditional / time-bound / mixed negation trap detection
        if (/\\b(without|except|only|partial|instead|remove|add|swap|change size|change color|blue|red|black|shirt|item|piece)\\b/.test(norm)) {{
          return {{ intent: "NEEDS_REVIEW", decision: "HUMAN_REVIEW", band: "AMBER", type: "Scoped / partial-order guard", reason: "Modifies specific items or scope instead of confirming the whole order. Routed to human review.", norm: norm }};
        }}
        if (/\\b(after|before|tomorrow|later|evening|morning|pm|am|baje|kal|parson|would|could|might|if|unless|when|until|ruko|wait|hold|baad)\\b/.test(norm)) {{
          return {{ intent: "NEEDS_REVIEW", decision: "HUMAN_REVIEW", band: "AMBER", type: "Conditional / time-bound guard", reason: "Contains a time condition, delay, or hypothetical qualifier. Never auto-commits.", norm: norm }};
        }}
        if (/\\b(confirm|yes|haan|han|bhej)\\b/.test(norm) && /\\b(nahi|nahin|nhi|not|no|cancel|mat|don't)\\b/.test(norm)) {{
          return {{ intent: "NEEDS_REVIEW", decision: "HUMAN_REVIEW", band: "AMBER", type: "Mixed / negated reply guard", reason: "Mixes confirmation and negation signals. Routed safely to human review.", norm: norm }};
        }}
        if (CONFIRM_SHORTHAND.has(norm)) {{
          return {{ intent: "CONFIRM", decision: "SHIP", band: "GREEN", type: "Sandbox Roman Urdu whole-order phrase", reason: "Clear whole-order confirmation phrase (live serving uses the stricter allowlist in verification.py).", norm: norm }};
        }}
        if (DENY_SHORTHAND.has(norm)) {{
          return {{ intent: "DENY", decision: "HOLD_CANCEL", band: "RED", type: "Sandbox Roman Urdu whole-order phrase", reason: "Clear whole-order cancellation phrase (live serving uses the stricter allowlist in verification.py).", norm: norm }};
        }}
        if (/\\b(address|pata|location|landmark)\\b/.test(norm) && /\\b(change|update|galat|wrong|badal|tabdeel|new)\\b/.test(norm)) {{
          return {{ intent: "NEEDS_REVIEW (address_change)", decision: "HUMAN_REVIEW", band: "AMBER", type: "Bounded intent (buyer_intent.py)", reason: "Buyer requested an address change. Operator must update address before dispatch.", norm: norm }};
        }}
        if (/\\b(what day|when will|delivery date|delivery time|eta|kab)\\b/.test(norm)) {{
          return {{ intent: "NEEDS_REVIEW (delivery_inquiry)", decision: "HUMAN_REVIEW", band: "AMBER", type: "Bounded intent (buyer_intent.py)", reason: "Buyer asked about delivery timing rather than confirming or cancelling.", norm: norm }};
        }}
        if (/\\b(refund|discount|return|price|kitne|paisa|paise|payment)\\b/.test(norm)) {{
          return {{ intent: "NEEDS_REVIEW (staff_request)", decision: "HUMAN_REVIEW", band: "AMBER", type: "Bounded intent (buyer_intent.py)", reason: "Buyer raised a pricing/payment/refund question — escalate to staff.", norm: norm }};
        }}
        return {{ intent: "NEEDS_REVIEW", decision: "HUMAN_REVIEW", band: "AMBER", type: "Safe fallback (UNCLEAR)", reason: "Phrase is outside approved whole-order confirmations/cancellations. Keeps prior decision pending human review.", norm: norm }};
      }}

      var replyInput = document.getElementById("reply-input");
      function updateReplyParser() {{
        var res = classifyReply(replyInput.value);
        var card = document.getElementById("reply-result");
        card.className = "result-card band-" + res.band;
        document.getElementById("reply-intent").textContent = res.intent;
        document.getElementById("reply-match-type").textContent = res.type;
        document.getElementById("reply-decision").textContent = res.decision;
        document.getElementById("reply-reason").textContent = res.reason;
        document.getElementById("reply-normalized").textContent = res.norm;
      }}
      replyInput.addEventListener("input", updateReplyParser);
      document.querySelectorAll("[data-reply]").forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          replyInput.value = btn.getAttribute("data-reply");
          updateReplyParser();
        }});
      }});
      updateReplyParser();

      // --- SECTION 4: OPERATING COST & BREAK-EVEN CALCULATOR ---
      var TIERS = {{
        tierA: {{ infra: 9685, support: 15000 }},
        tierB: {{ infra: 55345, support: 45000 }},
        tierC: {{ infra: 136960, support: 120000 }}
      }};

      var costEls = {{
        orders: document.getElementById("cost-orders"),
        rto: document.getElementById("cost-rto"),
        fee: document.getElementById("cost-fee"),
        wa: document.getElementById("cost-wa"),
        vrate: document.getElementById("cost-vrate"),
        tier: document.getElementById("cost-tier"),
        support: document.getElementById("cost-include-support"),
        voice: document.getElementById("cost-include-voice")
      }};

      function updateCostCalc() {{
        var orders = Number(costEls.orders.value);
        var rtoPct = Number(costEls.rto.value);
        var fee = Number(costEls.fee.value);
        var waRate = Number(costEls.wa.value);
        var vRatePct = Number(costEls.vrate.value);
        var tier = TIERS[costEls.tier.value] || TIERS.tierB;
        var incSupport = costEls.support.checked;
        var incVoice = costEls.voice.checked;

        document.getElementById("val-cost-orders").textContent = orders.toLocaleString("en-PK");
        document.getElementById("val-cost-rto").textContent = rtoPct + "%";
        document.getElementById("val-cost-fee").textContent = "PKR " + fee.toLocaleString("en-PK");
        document.getElementById("val-cost-wa").textContent = "PKR " + waRate.toFixed(2);
        document.getElementById("val-cost-vrate").textContent = vRatePct + "%";

        var verifiedOrders = orders * (vRatePct / 100);
        var infraCost = tier.infra;
        var waCost = verifiedOrders * waRate;
        var voiceCost = incVoice ? verifiedOrders * 0.12 * 1.0 : 0;
        var supportCost = incSupport ? tier.support : 0;

        var totalCost = infraCost + waCost + voiceCost + supportCost;
        var costPerOrder = orders > 0 ? totalCost / orders : 0;
        var bePp = fee > 0 ? (costPerOrder / fee) * 100 : 0;
        var beParcels = orders * (bePp / 100);
        var baselineRtos = orders * (rtoPct / 100);
        var baselineLoss = baselineRtos * fee;
        var shareOfBaseline = baselineRtos > 0 ? (beParcels / baselineRtos) * 100 : 0;

        document.getElementById("out-total-pkr").textContent = fmtPKR(totalCost);
        document.getElementById("out-verified-count").textContent =
          Math.round(verifiedOrders).toLocaleString("en-PK") + " orders verified / mo";
        document.getElementById("out-per-order").textContent = "PKR " + costPerOrder.toFixed(2);
        document.getElementById("out-be-pp").textContent = bePp.toFixed(2) + " pp";
        document.getElementById("out-be-parcels").textContent =
          Math.ceil(beParcels).toLocaleString("en-PK") + " fewer RTOs / mo";
        document.getElementById("out-baseline-loss").textContent = fmtPKR(baselineLoss);
        document.getElementById("out-be-share").textContent =
          shareOfBaseline.toFixed(1) + "% of baseline RTOs";

        var denom = totalCost > 0 ? totalCost : 1;
        document.getElementById("bar-infra").style.width = ((infraCost / denom) * 100).toFixed(2) + "%";
        document.getElementById("bar-wa").style.width = ((waCost / denom) * 100).toFixed(2) + "%";
        document.getElementById("bar-voice").style.width = ((voiceCost / denom) * 100).toFixed(2) + "%";
        document.getElementById("bar-support").style.width = ((supportCost / denom) * 100).toFixed(2) + "%";

        document.getElementById("leg-infra").textContent = fmtPKR(infraCost);
        document.getElementById("leg-wa").textContent = fmtPKR(waCost);
        document.getElementById("leg-voice").textContent = fmtPKR(voiceCost);
        document.getElementById("leg-support").textContent = fmtPKR(supportCost);
      }}

      Object.keys(costEls).forEach(function (k) {{
        costEls[k].addEventListener("input", updateCostCalc);
        costEls[k].addEventListener("change", updateCostCalc);
      }});

      document.querySelectorAll("[data-cost-preset]").forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          var id = btn.getAttribute("data-cost-preset");
          if (id === "1k") {{
            costEls.orders.value = 1000; costEls.tier.value = "tierA"; costEls.wa.value = 4.15; costEls.vrate.value = 50;
          }} else if (id === "10k") {{
            costEls.orders.value = 10000; costEls.tier.value = "tierB"; costEls.wa.value = 4.15; costEls.vrate.value = 50;
          }} else if (id === "50k") {{
            costEls.orders.value = 50000; costEls.tier.value = "tierC"; costEls.wa.value = 4.15; costEls.vrate.value = 50;
          }} else if (id === "3msg") {{
            costEls.wa.value = 12.45;
          }}
          updateCostCalc();
        }});
      }});
      updateCostCalc();
    }})();
  </script>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--benchmark",
        type=Path,
        default=DEFAULT_BENCHMARK_JSON,
        help="Path to reliability_benchmark.json (optional; placeholder rendered if absent)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_HTML,
        help="Output path for the self-contained sandbox HTML",
    )
    args = parser.parse_args()

    reliability_data = load_reliability_data(args.benchmark)
    output_html = build_html(reliability_data, args.benchmark)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(output_html, encoding="utf-8")

    status = "embedded benchmark JSON" if reliability_data is not None else "placeholder (benchmark JSON missing)"
    print(f"Generated {args.output} ({len(output_html):,} bytes, {status})")


if __name__ == "__main__":
    main()
