"""Small password-login UI. All roles and machine access come from FastAPI."""

from pathlib import Path
import sys
from urllib.parse import urlparse

import httpx
import streamlit as st

# Streamlit executes this file directly; make the backend configuration importable.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.core.config import load_settings
from frontend.chat_view import admin_activity, worker_chat
from frontend.observability_view import observability

st.set_page_config(page_title="Manufacturing assistant", page_icon="🏭", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
.stMainBlockContainer { max-width: 1100px; padding-top: 2rem; padding-bottom: 5rem; }
[data-testid="stSidebar"] { border-right: 1px solid #e1e8ef; }
[data-testid="stChatMessage"] { border: 1px solid #e3eaf0; border-radius: 16px; padding: 1.2rem; background: #fff; }
.assistant-paragraph { font-family: inherit; font-size: 1rem; line-height: 1.7; color: #193347; margin-bottom: .65rem; }
.source-chip { display: inline-block; background: #e8f5f1; color: #176951; padding: 2px 9px; border-radius: 6px; font-size: .78rem; margin-right: 5px; }
.workspace-label { color: #6a7c8b; font-size: .72rem; font-weight: 700; letter-spacing: .12em; margin-top: 1.5rem; }
[data-testid="stChatInput"] { border-radius: 14px; }
</style>""", unsafe_allow_html=True)
API_URL = load_settings().api_base_url.rstrip("/")


class ApiError(RuntimeError):
    """Show useful UI errors without exposing request headers or passwords."""


def api(method, path, *, credentials=None, body=None, raw=False):
    # Basic auth is approved only for this local prototype, never a remote URL.
    if urlparse(API_URL).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ApiError("API_BASE_URL must point to the local computer for this prototype.")
    try:
        response = httpx.request(method, API_URL + path,
                                 auth=credentials or st.session_state.get("credentials"),
                                 json=body, timeout=180, follow_redirects=False)
    except httpx.RequestError:
        raise ApiError("Cannot reach the backend. Start FastAPI and try again.") from None
    if response.status_code >= 400:
        if response.status_code == 401:
            st.session_state.pop("credentials", None)
            raise ApiError("Sign in with a valid username and password.")
        try:
            detail = response.json().get("detail", "Request failed.")
        except ValueError:
            detail = "The backend returned an unexpected response."
        raise ApiError(str(detail))
    if response.status_code >= 300:
        raise ApiError("Unexpected backend redirect; check API_BASE_URL.")
    return response.content if raw else response.json()


def sign_in():
    st.title("Manufacturing assistant")
    st.caption("Your machine manuals. Clear answers. Sources you can inspect.")
    st.subheader("Welcome back")
    # Never put passwords in URLs, cached functions, browser storage, or logs.
    with st.form("login", clear_on_submit=True):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
    if submitted:
        try:
            credentials = (username, password)
            api("GET", "/auth/me", credentials=credentials)
            st.session_state["credentials"] = credentials
            st.rerun()
        except ApiError as exc:
            st.error(str(exc))
    st.stop()


def admin_view(machines):
    st.header("Worker accounts")
    labels = {m["id"]: f'{m["id"]} · {m["name"]} · Floor {m["floor"]}' for m in machines}
    with st.form("create_worker", clear_on_submit=True):
        username = st.text_input("New worker username", help="3-64 letters, digits, dots, hyphens or underscores.")
        password = st.text_input("Worker password", type="password", help="Choose the worker's password. It will be stored as a hash.")
        confirm = st.text_input("Confirm worker password", type="password")
        grants = st.multiselect("Machine access", list(labels), format_func=labels.get)
        submitted = st.form_submit_button("Create worker", type="primary")
    if submitted:
        if not password or password != confirm:
            st.error("Enter a password and make sure both password fields match.")
        else:
            created = api("POST", "/admin/workers", body={"username": username, "password": password, "machine_ids": grants})
            st.success(f'Created worker {created["user"]["username"]} with the password you chose.')

    workers = api("GET", "/admin/workers")
    if not workers:
        st.info("No workers yet. Create an account above.")
        return
    st.subheader("Edit machine access")
    names = {worker["id"]: worker["username"] for worker in workers}
    worker_id = st.selectbox("Worker", list(names), format_func=names.get)
    current = api("GET", f"/admin/workers/{worker_id}/machines")["machine_ids"]
    # A worker-specific form key prevents grants leaking between editor selections.
    with st.form(f"grants_{worker_id}"):
        grants = st.multiselect("Allowed machines", list(labels), default=current, format_func=labels.get)
        if st.form_submit_button("Save access"):
            api("PUT", f"/admin/workers/{worker_id}/machines", body={"machine_ids": grants})
            st.success("Machine access saved.")


if "credentials" not in st.session_state:
    sign_in()

try:
    # Recheck credentials and the backend role on every UI rerun.
    user = api("GET", "/auth/me")
    st.sidebar.title("🏭 Plant workspace")
    st.sidebar.caption(f'{user["username"]} · {user["role"].capitalize()}')
    if st.sidebar.button("Sign out"):
        # Basic auth has no server session: discard all app-local state instead.
        st.session_state.clear()
        st.rerun()
    machines = api("GET", "/machines")
    if user["role"] == "admin":
        st.title("Plant administration")
        st.caption("Manage your team, machine access and question activity.")
        view = st.sidebar.radio("Administration", ["Team & access", "Question activity", "Observability"])
        if view == "Team & access":
            admin_view(machines)
        elif view == "Question activity":
            admin_activity(api)
        else:
            observability(api)
    elif not machines:
        st.info("No machine access yet. Ask your administrator to grant access.")
    else:
        lookup = {m["id"]: m for m in machines}
        st.sidebar.markdown('<div class="workspace-label">MACHINE</div>', unsafe_allow_html=True)
        selected = st.sidebar.selectbox("Select a machine", list(lookup), index=None,
                                format_func=lambda key: f'{key} · Floor {lookup[key]["floor"]}')
        if selected:
            machine = api("GET", f"/machines/{selected}")
            st.title(machine["name"])
            st.caption(f'{machine["id"]}  ·  Floor {machine["floor"]}  ·  Safety, maintenance and quality manuals')
            worker_chat(api, selected)
        else:
            st.title("Your floor. Your manuals.")
            st.write("Select a machine in the sidebar to start asking questions.")
            st.info("Only machines assigned to your account appear here.")
except ApiError as exc:
    st.error(str(exc))
    if "credentials" not in st.session_state and st.button("Back to sign in"):
        st.rerun()
