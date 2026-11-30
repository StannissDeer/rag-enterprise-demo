"""Quillmere Knowledge Assistant: Streamlit front end for the RAG API.

    streamlit run ui/streamlit_app.py

Talks to the FastAPI backend at API_URL (see .env). If the API is not reachable,
the app switches to a built-in MOCK backend so the UI can be developed and shown
without the rest of the stack. The sidebar says which backend is in use.
"""
import random
import sys
import time
from pathlib import Path

import requests
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402
from app.models import ROLES, Chunk, Response, Timings  # noqa: E402

ASK_TIMEOUT = 120        # the LLM runs on CPU on some machines
SHORT_TIMEOUT = 5
INGEST_TIMEOUT = 300     # embedding a long PDF can take a while
DEPARTMENTS = ["General", "HR", "IT", "Finance"]
SERVICES = ["ollama", "qdrant", "redis"]

st.set_page_config(page_title="Quillmere Knowledge Assistant", page_icon="📚", layout="wide")


# ---------------------------------------------------------------------------
# Backend: real API or mock
# ---------------------------------------------------------------------------

@st.cache_data(ttl=15, show_spinner=False)
def api_health() -> dict | None:
    """{'ollama': bool, 'qdrant': bool, 'redis': bool}, or None if the API is unreachable.

    Cached for 15 s: Streamlit reruns the script on every interaction, and an
    unreachable localhost port can take seconds to fail on Windows.
    """
    try:
        r = requests.get(f"{config.API_URL}/health", timeout=SHORT_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError):
        return None


def _mock_ask(question: str, role: str) -> Response:
    cache: dict = st.session_state.setdefault("mock_cache", {})
    key = (role, " ".join(question.lower().split()))
    if key in cache:
        cached = cache[key].model_copy(deep=True)
        cached.cache_hit = True
        cached.timings = Timings(embed_ms=38, cache_ms=4, total_ms=45)
        return cached

    q = question.lower()
    restricted = ("salary" in q or "bonus" in q) and role not in ("HR", "Manager") \
        or ("revenue" in q or "q3" in q) and role != "Manager"
    time.sleep(0.4)
    if restricted:
        resp = Response(
            answer="I could not find this in the documents available to your role. "
                   "Please contact HR or your manager.",
            refused=True,
            timings=Timings(embed_ms=41, cache_ms=3, retrieve_ms=12, total_ms=58),
        )
    else:
        source = Chunk(
            text="Document: Quillmere Systems – Remote Work Policy | Section: 1. Our Hybrid Model\n"
                 "Employees may work remotely for up to 3 days per week. Tuesday and Thursday are anchor days.",
            source="remote_work_policy.md", section="1. Our Hybrid Model", department="HR",
            allowed_roles=list(ROLES), chunk_id="remote_work_policy.md:1", score=0.912,
        )
        llm = random.uniform(2500, 4500)
        resp = Response(
            answer=f"(mock answer) You asked: “{question}”. In the real app the LLM answers from the "
                   "retrieved documents, e.g. up to 3 remote days per week [remote_work_policy.md].",
            sources=[source],
            timings=Timings(embed_ms=42, cache_ms=3, retrieve_ms=15, llm_ms=llm, total_ms=llm + 65),
        )
    cache[key] = resp
    return resp


def api_ask(question: str, role: str, mock: bool) -> Response:
    if mock:
        return _mock_ask(question, role)
    r = requests.post(f"{config.API_URL}/ask", json={"question": question, "role": role}, timeout=ASK_TIMEOUT)
    r.raise_for_status()
    return Response.model_validate(r.json())


def api_ingest(file, roles: list[str], department: str, mock: bool) -> dict:
    if mock:
        time.sleep(0.8)
        invalidated = len(st.session_state.get("mock_cache", {}))
        st.session_state["mock_cache"] = {}
        return {"chunks": random.randint(6, 10), "invalidated": invalidated}
    r = requests.post(
        f"{config.API_URL}/ingest",
        files={"file": (file.name, file.getvalue(), file.type or "application/octet-stream")},
        data={"allowed_roles": ",".join(roles), "department": department},
        timeout=INGEST_TIMEOUT,
    )
    r.raise_for_status()
    return r.json()


def api_clear_cache(mock: bool) -> int:
    if mock:
        n = len(st.session_state.get("mock_cache", {}))
        st.session_state["mock_cache"] = {}
        return n
    r = requests.post(f"{config.API_URL}/cache/clear", timeout=SHORT_TIMEOUT)
    r.raise_for_status()
    return int(r.json().get("deleted", 0))


def error_text(e: Exception) -> str:
    if isinstance(e, requests.Timeout):
        return "The backend did not answer in time. Is Ollama busy or still loading the model?"
    if isinstance(e, requests.ConnectionError):
        return f"Cannot reach the API at {config.API_URL}."
    if isinstance(e, requests.HTTPError) and e.response is not None:
        try:
            detail = e.response.json().get("detail", e.response.text)
        except ValueError:
            detail = e.response.text
        return f"API error {e.response.status_code}: {detail}"
    return str(e)


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

health = api_health()
api_up = health is not None
st.session_state.setdefault("history", [])

with st.sidebar:
    st.header("Settings")
    role = st.selectbox("Your role", ROLES, key="role")

    st.subheader("System status")
    if api_up:
        dots = "  ".join(f"{'🟢' if health.get(s) else '🔴'} {s.capitalize()}" for s in SERVICES)
        st.markdown(f"🟢 API &nbsp; {dots}")
    else:
        st.markdown("🔴 API &nbsp; " + "  ".join(f"⚪ {s.capitalize()}" for s in SERVICES))
    mock = st.toggle("Mock backend", value=not api_up, disabled=not api_up,
                     help="Answers come from a built-in fake backend. "
                          "Forced on while the API is not reachable.")
    if not api_up:
        st.caption(f"API not reachable at {config.API_URL}; using mock answers.")
    if st.button("Refresh status", use_container_width=True):
        api_health.clear()
        st.rerun()

    st.divider()
    st.subheader("Upload document")
    upload = st.file_uploader("PDF, Markdown or text", type=["pdf", "md", "txt"])
    allowed = st.multiselect("Allowed roles", [r for r in ROLES if r != "Manager"],
                             default=["Employee", "HR", "IT"],
                             help="Manager can always see every document and is added automatically.")
    st.caption("Manager is always included.")
    department = st.selectbox("Department", DEPARTMENTS, index=1)
    if st.button("Ingest", type="primary", use_container_width=True, disabled=upload is None):
        roles = allowed + ["Manager"]
        with st.spinner(f"Indexing {upload.name} ..."):
            try:
                res = api_ingest(upload, roles, department, mock)
                st.success(f"{res['chunks']} chunks indexed, {res['invalidated']} cache entries invalidated")
            except Exception as e:  # show any backend problem in the UI instead of a stack trace
                st.error(error_text(e))

    st.divider()
    if st.button("Clear cache", use_container_width=True, help="Useful right before the demo"):
        try:
            st.success(f"{api_clear_cache(mock)} cache entries deleted")
        except Exception as e:
            st.error(error_text(e))
    if st.button("Clear chat", use_container_width=True):
        st.session_state["history"] = []
        st.rerun()


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

def render_answer(resp: Response) -> None:
    if resp.refused:
        st.badge("NO ACCESS", color="orange", icon=":material/block:")
    elif resp.cache_hit:
        st.badge("CACHE HIT", color="green", icon=":material/bolt:")
    else:
        st.badge("CACHE MISS", color="gray", icon=":material/search:")
    st.markdown(resp.answer)

    t = resp.timings
    cols = st.columns(5)
    for col, (label, value) in zip(cols, [("Embed", t.embed_ms), ("Cache", t.cache_ms),
                                          ("Retrieve", t.retrieve_ms), ("LLM", t.llm_ms),
                                          ("Total", t.total_ms)]):
        col.metric(label, f"{value:,.0f} ms")

    if resp.sources:
        with st.expander(f"Sources ({len(resp.sources)})"):
            for i, c in enumerate(resp.sources, 1):
                st.markdown(f"**{i}. {c.source}** › {c.section or '—'} · score `{c.score:.3f}`")
                st.text(c.text)


st.title("📚 Quillmere Knowledge Assistant")
st.caption("Ask about company policies. Answers only use documents your role is allowed to see."
           + ("  ·  **Mock backend**" if mock else ""))

for turn in st.session_state["history"]:
    with st.chat_message("user"):
        st.markdown(f"`{turn['role']}` {turn['question']}")
    with st.chat_message("assistant"):
        if turn.get("error"):
            st.error(turn["error"])
        else:
            render_answer(Response.model_validate(turn["response"]))

question = st.chat_input(f"Ask a question as {role} ...")
if question:
    with st.chat_message("user"):
        st.markdown(f"`{role}` {question}")
    with st.chat_message("assistant"):
        turn = {"role": role, "question": question}
        with st.spinner("Thinking ..."):
            try:
                resp = api_ask(question, role, mock)
                turn["response"] = resp.model_dump()
            except Exception as e:
                turn["error"] = error_text(e)
        if "error" in turn:
            st.error(turn["error"])
        else:
            render_answer(resp)
    st.session_state["history"].append(turn)
