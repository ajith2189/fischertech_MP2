"""charts.py - timing charts (Gantt) from the per-scan simulation trace.

Trace entries (from codesys_simulate.py / sim_result.json): [state, seconds since first entry, out-word].
out-word bits 0-3 = Q1-Q4, bits 8-13 = Q5-Q10 (see SIM_MACHINE).
"""

import altair as alt

SERIES = "#257de0"      # one series -> one hue (reference palette slot 1)
CRITICAL = "#dc3c3d"    # status: critical, only for FAULT 900 (always with the label "FAULT")
OUTPUTS = [(0, "Q1 slider 1 fwd"), (1, "Q2 slider 1 back"), (2, "Q3 slider 2 fwd"), (3, "Q4 slider 2 back"),
           (8, "Q5 feed belt"), (9, "Q6 milling belt"), (10, "Q7 milling motor"), (11, "Q8 drilling belt"),
           (12, "Q9 drilling motor"), (13, "Q10 exit belt")]
TAIL_S = 0.3            # the last entry has no end: draw it this long


def state_segments(trace: list) -> list[dict]:
    rows = []
    for i, (state, t, _out) in enumerate(trace):
        if rows and rows[-1]["state"] == state:
            continue
        rows.append({"state": int(state), "start": round(t, 3)})
    for i, r in enumerate(rows):
        r["end"] = rows[i + 1]["start"] if i + 1 < len(rows) else r["start"] + TAIL_S
        r["seconds"] = round(r["end"] - r["start"], 3)
        r["label"] = "900 FAULT" if r["state"] == 900 else str(r["state"])
        r["kind"] = "fault" if r["state"] == 900 else "state"
    return rows


def output_segments(trace: list) -> list[dict]:
    rows = []
    end = trace[-1][1] + TAIL_S if trace else 0
    for bit, name in OUTPUTS:
        on_at = None
        for state, t, out in trace:
            on = bool(int(out) >> bit & 1)
            if on and on_at is None:
                on_at = t
            elif not on and on_at is not None:
                rows.append({"output": name, "start": round(on_at, 3), "end": round(t, 3),
                             "seconds": round(t - on_at, 3)})
                on_at = None
        if on_at is not None:
            rows.append({"output": name, "start": round(on_at, 3), "end": round(end, 3),
                         "seconds": round(end - on_at, 3)})
    return rows


def timing_chart(trace: list, title: str = "", width="container") -> alt.VConcatChart | None:
    """States (top) and outputs (bottom) on one shared time axis."""
    states = state_segments(trace)
    if not states:
        return None
    order = list(dict.fromkeys(r["label"] for r in states))          # order of first appearance
    x = alt.X("start:Q", title="time (s)", scale=alt.Scale(domain=[0, states[-1]["end"]]))
    top = alt.Chart(alt.Data(values=states)).mark_bar(height=12, cornerRadius=3).encode(
        x=x, x2="end:Q",
        y=alt.Y("label:N", sort=order, title="state"),
        color=alt.Color("kind:N", scale=alt.Scale(domain=["state", "fault"], range=[SERIES, CRITICAL]),
                        legend=None),
        tooltip=[alt.Tooltip("label:N", title="state"), alt.Tooltip("start:Q", title="entered at (s)"),
                 alt.Tooltip("seconds:Q", title="lasted (s)")],
    ).properties(height=max(120, 18 * len(order)), width=width, title=title)
    outs = output_segments(trace)
    names = [n for _, n in OUTPUTS]
    bottom = alt.Chart(alt.Data(values=outs or [{"output": names[0], "start": 0, "end": 0, "seconds": 0}])
                       ).mark_bar(height=10, cornerRadius=3, color=SERIES).encode(
        x=x, x2="end:Q",
        y=alt.Y("output:N", sort=names, title="output on", scale=alt.Scale(domain=names)),
        tooltip=[alt.Tooltip("output:N"), alt.Tooltip("start:Q", title="on at (s)"),
                 alt.Tooltip("seconds:Q", title="on for (s)")],
    ).properties(height=18 * len(names), width=width)
    return alt.vconcat(top, bottom).resolve_scale(x="shared").configure_axis(
        grid=True, gridOpacity=0.3, domainOpacity=0.4).configure_view(stroke=None)
