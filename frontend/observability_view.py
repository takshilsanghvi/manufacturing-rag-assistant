"""A lightweight admin overview; measured operations are not answer accuracy."""

import streamlit as st

from frontend.chat_view import local_time, show_answer


def seconds(value):
    return round(value / 1000, 3) if value is not None else None


def rate(count, denominator):
    return f"{count / denominator:.1%}" if denominator else "—"


def observability(api):
    st.header("Observability")
    st.caption("A rough operational view of accepted chat questions. This does not measure answer correctness.")
    filters = st.columns([2, 2, 1])
    periods = {"Last 24 hours": 1, "Last 7 days": 7, "Last 30 days": 30, "All history": 0}
    period = filters[0].selectbox("Time range", list(periods), index=1)
    machine = filters[1].selectbox("Machine filter", ["All machines", "MX-101", "PR-202", "PK-303"])
    filters[2].button("Refresh metrics", width="stretch")  # Clicking reruns the read-only queries.
    url = f"/admin/observability?days={periods[period]}"
    if machine != "All machines":
        url += "&machine_id=" + machine
    data = api("GET", url)
    completed = data["completed_requests"]
    outcomes = data["outcomes"]
    latency = data["latency"]["total_ms"]
    cards = st.columns(4)
    cards[0].metric("Questions", data["total_requests"])
    cards[1].metric("Error rate", rate(outcomes.get("error", 0), completed))
    cards[2].metric("Abstention rate", rate(outcomes.get("abstained", 0), completed))
    cards[3].metric("Avg. pipeline time", f'{latency["average_ms"] / 1000:.2f}s' if latency["average_ms"] is not None else "—")
    st.caption(f'{completed} completed · {data["pending_requests"]} in progress · {data["active_users"]} active users. '
               f'Latency available for {latency["samples"]} requests; older requests have no timing data.')
    if not data["total_requests"]:
        st.info("No questions in this time range. Ask a question as a worker, then refresh this view.")

    left, right = st.columns(2)
    with left:
        st.subheader("Answer outcomes")
        if outcomes:
            st.bar_chart({"Outcome": list(outcomes), "Questions": list(outcomes.values())}, x="Outcome", y="Questions")
    with right:
        st.subheader("Questions by machine")
        if data["per_machine"]:
            st.bar_chart({"Machine": list(data["per_machine"]), "Questions": list(data["per_machine"].values())}, x="Machine", y="Questions")

    st.subheader("Source routing")
    st.metric("All-category fallbacks", rate(data["fallback_requests"], data["routing_observed"]),
              help="Fallback requests divided by requests with recorded routing decisions; not all historical questions.")
    st.caption(f'{data["fallback_requests"]} of {data["routing_observed"]} recorded routes. Multi-category questions count in each selected category.')
    left, right = st.columns(2)
    with left:
        st.dataframe([{"Category": key, "Selections": value} for key, value in data["categories"].items()], hide_index=True, width="stretch")
    with right:
        st.dataframe([{"Fallback reason": key, "Requests": value} for key, value in data["fallback_reasons"].items()], hide_index=True, width="stretch")

    st.subheader("Pipeline latency")
    names = {"total_ms": "Total pipeline", "routing_ms": "Routing", "retrieval_ms": "Retrieval (includes embedding)", "generation_ms": "Answer + citation validation"}
    st.dataframe([{"Stage": names[key], "Measured requests": value["samples"],
                   "Average (s)": seconds(value["average_ms"]), "p95 (s)": seconds(value["p95_ms"])}
                  for key, value in data["latency"].items()], hide_index=True, width="stretch")
    st.caption("Pipeline timing excludes browser rendering, authentication and final database persistence. p95 is descriptive and unstable with few requests.")

    st.subheader("Reported token usage")
    if not data["usage_observed_requests"]:
        st.info("No token telemetry in this window yet. New questions will populate these counters.")
    st.dataframe([{"Stage": stage.capitalize(), "SDK calls": values["api_calls"],
                   "Usage reports": values["reported_calls"], "Input tokens": values["input_tokens"],
                   "Output tokens": values["output_tokens"], "Total tokens": values["total_tokens"]}
                  for stage, values in data["usage"].items()], hide_index=True, width="stretch")
    st.caption("Only usage returned by OpenAI for instrumented chat requests is counted. Earlier requests, ingestion, evaluations and unreported failures/retries are excluded. These are not billing totals.")
    if data["error_kinds"]:
        st.dataframe([{"Error category": key, "Requests": value} for key, value in data["error_kinds"].items()], hide_index=True, width="stretch")

    st.subheader("Recent requests")
    traces = data["recent_traces"]
    if traces:
        st.dataframe([{"Request ID": row["id"], "Time": local_time(row["created_at"]), "User": row["username"],
                       "Machine": row["machine_id"], "Outcome": row["status"], "Pipeline (s)": seconds(row["total_ms"]),
                       "Sources searched": ", ".join(row["document_types"]) or "Unavailable",
                       "Fallback": row["fallback_reason"], "Reported tokens": row["reported_tokens"]}
                      for row in traces], hide_index=True, width="stretch")
        finished = {row["id"]: row for row in traces if row["status"] != "pending"}
        selected = st.selectbox("Inspect a request", list(finished), index=None,
                                format_func=lambda key: f'#{key} · {finished[key]["machine_id"]} · {finished[key]["status"]}')
        if selected is not None:
            turn = api("GET", f"/admin/observability/traces/{selected}")
            with st.expander(f'Request #{selected}: question, answer and trace', expanded=True):
                st.write(turn["question"])
                show_answer(api, turn)
                st.caption("Stage timings, reported usage, route and model configuration")
                st.json(turn["configuration"])
                st.caption("Retrieved chunk IDs")
                st.json(turn["retrieved_chunk_ids"])

    st.divider()
    st.subheader("Saved development evaluations")
    st.caption("Small smoke sets, not held-out gold-set or live answer accuracy. These saved snapshots are not affected by the filters above and may predate recent changes.")
    for column, evaluation in zip(st.columns(3), data["evaluations"]):
        value = f'{evaluation["passed"]}/{evaluation["total"]}' if evaluation["state"] == "saved" else "Not available"
        column.metric(evaluation["name"], value)
        if evaluation["saved_at"]:
            column.caption("Saved " + local_time(evaluation["saved_at"]))
