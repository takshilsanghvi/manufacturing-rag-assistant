"""Worker conversations and administrator activity, backed entirely by FastAPI."""

from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

import streamlit as st


def local_time(value):
    return datetime.fromisoformat(value).astimezone(ZoneInfo("America/New_York")).strftime("%b %d, %I:%M %p %Z")


def answer_paragraph(text):
    # Escape model text before using our own HTML for readable typography.
    st.markdown('<div class="assistant-paragraph">' + escape(text).replace("\n", "<br>") + '</div>', unsafe_allow_html=True)


def show_answer(api, turn):
    answer = turn["answer"]
    if answer["status"] == "error":
        st.error(answer["message"])
        return
    if answer["status"] == "partial":
        st.warning("Only part of this question is supported by the retrieved manuals.")
    elif answer["status"] == "conflict":
        st.warning("The retrieved sources conflict. Review the passages below.")
    if answer["message"]:
        answer_paragraph(answer["message"])
    for claim in answer["claims"]:
        # Plain text prevents model-supplied HTML/links from becoming UI actions.
        answer_paragraph(claim["text"])
        st.markdown(''.join('<span class="source-chip">' + escape(source) + '</span>' for source in claim["source_ids"]), unsafe_allow_html=True)
    if answer["missing_information"]:
        st.write("Information I could not establish from these passages:")
        for missing in answer["missing_information"]:
            st.text(missing)
    for source in answer["sources"]:
        meta = source["metadata"]
        label = f'{source["citation_id"]} · {meta["filename"]} · PDF page {meta["pdf_page_number"]} · {meta["section_heading"]}'
        with st.expander(label):
            st.caption(f'Revision {meta["version"]} · {meta["machine_id"]}')
            if meta["printed_page_label"] != str(meta["pdf_page_number"]):
                st.caption(f'Printed page label: {meta["printed_page_label"]}')
            st.text(source["passage"])
            if meta["document_id"] == "SAF-001":
                st.caption("Shared safety handbook: this is the authorized machine-scoped excerpt. The full multi-machine PDF is not downloadable here.")
                continue
            key = f'{turn["id"]}_{source["citation_id"]}'
            if st.button("Get source PDF", key="get_" + key):
                # Download requests are authenticated and grants are rechecked
                # in FastAPI, even for sources in an older saved answer.
                data = api("GET", f'/machines/{meta["machine_id"]}/manuals/{meta["document_id"]}', raw=True)
                st.download_button("Download PDF", data, file_name=meta["filename"],
                                   mime="application/pdf", key="download_" + key)


def worker_chat(api, machine_id):
    key = f"conversation_{machine_id}"
    if st.sidebar.button("New conversation", key=f"new_{machine_id}", type="primary", width="stretch"):
        created = api("POST", "/conversations", body={"machine_id": machine_id})
        st.session_state[key] = created["id"]
        st.rerun()
    conversations = api("GET", f"/conversations?machine_id={machine_id}")
    conversation_id = None
    detail = {"turns": []}
    st.sidebar.markdown('<div class="workspace-label">CHAT HISTORY</div>', unsafe_allow_html=True)
    if conversations:
        labels = {c["id"]: c.get("title") or "New conversation" for c in conversations}
        if key in st.session_state and st.session_state[key] not in labels:
            del st.session_state[key]
        conversation_id = st.sidebar.radio("Chat history", list(labels), format_func=labels.get, key=key, label_visibility="collapsed")
        detail = api("GET", f"/conversations/{conversation_id}")
        st.sidebar.caption(local_time(detail["created_at"]))
    else:
        st.sidebar.caption("Your conversations will appear here.")
    suggested = None
    if not detail["turns"]:
        st.subheader("What would you like to know?")
        st.write("Ask about an alarm, a safety procedure or a quality check. Answers include the relevant manual passages.")
        examples = [("Troubleshoot an alarm", "What does E101 mean and what should I check?"),
                    ("Safe access", "What safety rules apply before accessing this machine?"),
                    ("Quality checks", "What are this machine's product acceptance criteria?")]
        for index, (column, (label, prompt)) in enumerate(zip(st.columns(3), examples)):
            if column.button(label, key=f"example_{machine_id}_{index}", width="stretch"):
                suggested = prompt
    for turn in detail["turns"]:
        with st.chat_message("user"):
            st.write(turn["question"])
        with st.chat_message("assistant"):
            show_answer(api, turn)
    question = st.chat_input("Ask a question about this machine…", max_chars=2000, key=f"question_{machine_id}_{conversation_id or 'new'}") or suggested
    if detail["turns"] and detail["turns"][-1]["answer"]["status"] == "error":
        if st.button("Retry last question"):
            question = detail["turns"][-1]["question"]
    if question:
        if conversation_id is None:
            created = api("POST", "/conversations", body={"machine_id": machine_id})
            conversation_id = created["id"]
            st.session_state[key] = conversation_id
        with st.chat_message("user"):
            st.write(question)
        with st.spinner("Finding the right manuals and preparing your answer..."):
            api("POST", f"/conversations/{conversation_id}/questions", body={"question": question})
        st.rerun()


def admin_activity(api):
    st.header("Question activity")
    page = st.number_input("Activity page (100 questions per page)", min_value=1, step=1)
    rows = api("GET", f"/admin/activity?limit=100&offset={(page-1)*100}")
    if not rows:
        st.info("No questions on this page yet.")
    for turn in rows:
        label = f'{local_time(turn["created_at"])} · {turn["username"]} · {turn["machine_id"]} · {turn["answer"]["status"]}'
        with st.expander(label):
            st.write(turn["question"])
            show_answer(api, turn)
            st.caption("Retrieved chunk IDs")
            st.json(turn["retrieved_chunk_ids"])
            st.caption("Model and retrieval configuration")
            st.json(turn["configuration"])
