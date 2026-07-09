from __future__ import annotations

import ast
import datetime as dt
import html
import math
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote, quote_plus

import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "assistant.db"
INDEX_PATH = BASE_DIR / "templates" / "index.html"
ENV_PATH = BASE_DIR / ".env"

app = FastAPI(title="Live AI Assistant")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


def load_env_file() -> None:
    if not ENV_PATH.exists():
        return

    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#") or "=" not in clean:
            continue
        key, value = clean.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()

STRICT_MODE = os.getenv("STRICT_MODE", "1").strip() not in {"0", "false", "False"}
ENABLE_LLM = os.getenv("ENABLE_LLM", "0").strip() in {"1", "true", "True"}
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini"


# -----------------------------
# Database helpers
# -----------------------------
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                memory_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )


def save_message(session_id: str, role: str, content: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (session_id, role, content, dt.datetime.utcnow().isoformat()),
        )


def fetch_recent_messages(session_id: str, limit: int = 12) -> list[dict[str, str]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT role, content
            FROM messages
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]


def clear_messages(session_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))


def add_memory(session_id: str, memory_text: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO memories (session_id, memory_text, created_at) VALUES (?, ?, ?)",
            (session_id, memory_text, dt.datetime.utcnow().isoformat()),
        )


def fetch_memories(session_id: str, limit: int = 8) -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT memory_text
            FROM memories
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
    return [row["memory_text"] for row in reversed(rows)]


def clear_session_data(session_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM memories WHERE session_id = ?", (session_id,))


# -----------------------------
# Tools
# -----------------------------
ALLOWED_AST_NODES = {
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.USub,
    ast.UAdd,
    ast.Constant,
    ast.Load,
    ast.Call,
    ast.Name,
}

ALLOWED_NAMES = {
    "abs": abs,
    "round": round,
    "max": max,
    "min": min,
    "sum": sum,
    "pow": pow,
    "sqrt": math.sqrt,
}


def safe_eval(expr: str) -> float:
    tree = ast.parse(expr, mode="eval")
    for node in ast.walk(tree):
        if type(node) not in ALLOWED_AST_NODES:
            raise ValueError(f"Unsafe expression element: {type(node).__name__}")
        if isinstance(node, ast.Name) and node.id not in ALLOWED_NAMES:
            raise ValueError(f"Name not allowed: {node.id}")
        if isinstance(node, ast.Call) and not isinstance(node.func, ast.Name):
            raise ValueError("Only simple function calls are allowed")
    return eval(compile(tree, "<expr>", "eval"), {"__builtins__": {}}, ALLOWED_NAMES)


def maybe_calculate(message: str) -> Optional[str]:
    cleaned = message.lower().replace("x", "*")
    candidates = re.findall(r"[-+*/().0-9\s^]+", cleaned)
    if not candidates:
        return None

    expr = max(candidates, key=len).strip().replace("^", "**")
    if len(expr) < 3 or not re.search(r"\d", expr):
        return None
    if not re.fullmatch(r"[\d\s.+\-*/()%]+", expr):
        return None

    try:
        result = safe_eval(expr)
    except Exception:
        return None

    return f"{expr} = {result}"


def fetch_web_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    url = "https://html.duckduckgo.com/html/?q=" + quote_plus(query)
    headers = {"User-Agent": "Mozilla/5.0"}
    response = requests.get(url, headers=headers, timeout=5)
    response.raise_for_status()
    html_text = response.text

    results: list[dict[str, str]] = []
    for match in re.finditer(
        r'<a rel="nofollow" class="result__a" href="(?P<url>.*?)".*?>(?P<title>.*?)</a>.*?class="result__snippet">(?P<snippet>.*?)</a>',
        html_text,
        re.DOTALL,
    ):
        title = re.sub(r"<.*?>", "", match.group("title"))
        snippet = re.sub(r"<.*?>", "", match.group("snippet"))
        link = html.unescape(match.group("url"))
        results.append(
            {
                "title": html.unescape(title).strip(),
                "url": link.strip(),
                "snippet": html.unescape(snippet).strip(),
            }
        )
        if len(results) >= max_results:
            break
    return results


def fetch_instant_answer(query: str) -> Optional[dict[str, str]]:
    url = "https://api.duckduckgo.com/?q=" + quote_plus(query) + "&format=json&no_html=1&skip_disambig=1"
    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=4)
    response.raise_for_status()
    data = response.json()

    answer = data.get("AbstractText") or data.get("Answer") or data.get("Definition")
    if not answer:
        return None

    source = data.get("AbstractSource") or data.get("AnswerType") or data.get("DefinitionSource") or "DuckDuckGo"
    source_url = data.get("AbstractURL") or data.get("DefinitionURL") or ""
    return {
        "answer": str(answer).strip(),
        "source": str(source).strip(),
        "url": str(source_url).strip(),
    }


def simplify_lookup_query(query: str) -> str:
    simplified = query.strip().rstrip("?.!")
    simplified = re.sub(
        r"(?i)^(what is|what are|who is|who are|define|explain|tell me about)\s+",
        "",
        simplified,
    ).strip()
    return simplified or query.strip()


def fetch_wikipedia_summary(query: str) -> Optional[dict[str, str]]:
    topic = simplify_lookup_query(query)
    if not topic:
        return None

    url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + quote(topic.replace(" ", "_"))
    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=4)
    response.raise_for_status()
    data = response.json()

    extract = str(data.get("extract") or "").strip()
    if not extract:
        return None

    return {
        "answer": extract,
        "source": "Wikipedia",
        "url": str(data.get("content_urls", {}).get("desktop", {}).get("page") or data.get("url") or "").strip(),
    }


def search_query_from_message(message: str, auto_search: bool) -> Optional[str]:
    text = message.strip()
    lower = text.lower()
    explicit_search_terms = ("search", "look up", "latest", "news", "verify", "source")

    if any(term in lower for term in explicit_search_terms):
        query = re.sub(
            r"^(search|look up|latest|news about|verify|source)\s+",
            "",
            text,
            flags=re.I,
        ).strip()
        return query or text

    if not auto_search:
        return None

    if lower in {"hi", "hello", "hey", "good morning", "good afternoon", "good evening", "thanks", "thank you", "thx"}:
        return None

    if extract_memory_instruction(text) or re.search(r"https?://\S+", text):
        return None

    if len(text) < 3:
        return None

    return text


def maybe_search(message: str, auto_search: bool = False) -> Optional[dict[str, Any]]:
    query = search_query_from_message(message, auto_search=auto_search)
    if not query:
        return None

    instant_answer: Optional[dict[str, str]] = None
    try:
        instant_answer = fetch_instant_answer(query)
    except Exception:
        instant_answer = None

    if not instant_answer:
        try:
            instant_answer = fetch_wikipedia_summary(query)
        except Exception:
            instant_answer = None

    if instant_answer:
        results = []
    else:
        try:
            results = fetch_web_search(query)
        except Exception:
            results = []

    return {"query": query, "instant_answer": instant_answer, "results": results}


def sentence_chunks(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", cleaned) if part.strip()]


def format_search_answer(search_attempt: dict[str, Any]) -> str:
    query = str(search_attempt.get("query", "")).strip()
    instant_answer = search_attempt.get("instant_answer")
    results = search_attempt.get("results") or []

    lines = [f"Answer for: {query}"]

    if instant_answer:
        sentences = sentence_chunks(str(instant_answer["answer"]))
        short_answer = " ".join(sentences[:2]) if sentences else str(instant_answer["answer"]).strip()
        details = sentences[2:5]
        lines.extend(
            [
                "",
                "Short answer:",
                short_answer,
            ]
        )
        if details:
            lines.extend(["", "Details:"])
            lines.extend(f"- {detail}" for detail in details)
        lines.extend(
            [
                "",
                "Source:",
                f"{instant_answer['source']}" + (f" - {instant_answer['url']}" if instant_answer.get("url") else ""),
            ]
        )
    elif results:
        top = results[0]
        lines.extend(
            [
                "",
                "Short answer:",
                top["snippet"] or top["title"],
                "",
                "Source:",
                f"{top['title']} - {top['url']}",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "I tried to search the web, but I could not fetch results right now.",
                "Check your internet connection and try again.",
            ]
        )

    if results:
        lines.append("")
        lines.append("Search results:")
        for index, item in enumerate(results[:5], 1):
            snippet = f"\n   {item['snippet']}" if item.get("snippet") else ""
            lines.append(f"{index}. {item['title']}{snippet}\n   {item['url']}")

    return "\n".join(lines)


def extract_memory_instruction(message: str) -> Optional[str]:
    text = message.strip()
    if re.match(r"(?i)^(remember that|remember|note that)\b", text):
        cleaned = re.sub(r"(?i)^(remember that|remember|note that)\s+", "", text).strip()
        cleaned = cleaned.rstrip(".")
        if cleaned:
            return cleaned
    return None


def maybe_url_summary(message: str) -> Optional[str]:
    url_match = re.search(r"https?://\S+", message)
    if not url_match:
        return None
    url = url_match.group(0).rstrip(".,)\"]")
    try:
        response = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        title = re.search(r"<title>(.*?)</title>", response.text, re.I | re.S)
        title_text = re.sub(r"\s+", " ", title.group(1)).strip() if title else "Page"
        return f"Fetched '{title_text}' successfully. URL: {url}"
    except Exception as exc:
        return f"I found a URL, but could not fetch it: {exc}"


# -----------------------------
# Response composition
# -----------------------------
def build_context(session_id: str, user_message: str, tool_results: list[str]) -> str:
    memories = fetch_memories(session_id)
    recent = fetch_recent_messages(session_id)
    now = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")

    parts = [
        "You are a verified-answer assistant for a resume project.",
        "Never invent facts. Use only the provided context and tool results.",
        "If something is unknown, say that you cannot verify it.",
        f"Current time: {now}",
    ]
    if memories:
        parts.append("User memories:")
        parts.extend(f"- {m}" for m in memories)
    if recent:
        parts.append("Recent conversation:")
        parts.extend(f"{m['role']}: {m['content']}" for m in recent)
    if tool_results:
        parts.append("Tool results:")
        parts.extend(f"- {t}" for t in tool_results)
    parts.append(f"User: {user_message}")
    return "\n".join(parts)


def deterministic_reply(message: str, tool_results: list[str]) -> str:
    if tool_results:
        if len(tool_results) == 1 and tool_results[0].startswith("Answer for:"):
            return tool_results[0]
        header = "Result:" if len(tool_results) == 1 else "Results:"
        return "\n\n".join([header, *tool_results])

    lowered = message.lower().strip()
    if lowered in {"hi", "hello", "hey", "good morning", "good afternoon", "good evening"}:
        return (
            "Hello. Ask me anything and I will search the web for a source-backed answer. "
            "I can also calculate exactly and save memories."
        )
    if lowered in {"thanks", "thank you", "thx"}:
        return "You are welcome."

    return (
        "I could not produce an answer from the available tools right now. "
        "Please check your internet connection or try a more specific question."
    )


def call_openai(prompt: str) -> str:
    if not (ENABLE_LLM and OPENAI_API_KEY):
        raise RuntimeError("LLM disabled")

    payload = {
        "model": OPENAI_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a strict verified-answer assistant. "
                    "Never invent facts. Use only the supplied context and tool results. "
                    "If the answer is uncertain, say so plainly."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.0,
    }
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    resp = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers=headers,
        json=payload,
        timeout=30,
    )
    if resp.status_code >= 400:
        raise HTTPException(status_code=500, detail=f"OpenAI API error: {resp.text}")
    data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


# -----------------------------
# Routes
# -----------------------------
@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/", response_class=HTMLResponse)
def home() -> HTMLResponse:
    return HTMLResponse(INDEX_PATH.read_text(encoding="utf-8"))


@app.get("/api/history")
def history(session_id: str) -> JSONResponse:
    return JSONResponse({"messages": fetch_recent_messages(session_id, limit=100)})


@app.delete("/api/history")
def clear_history(session_id: str) -> JSONResponse:
    clear_messages(session_id)
    return JSONResponse({"ok": True})


@app.get("/api/memory")
def memory(session_id: str) -> JSONResponse:
    return JSONResponse({"memories": fetch_memories(session_id)})


@app.delete("/api/session")
def clear_session(session_id: str) -> JSONResponse:
    clear_session_data(session_id)
    return JSONResponse({"ok": True})


@app.post("/api/chat")
def chat(payload: dict[str, Any]) -> JSONResponse:
    session_id = str(payload.get("session_id", "default")).strip() or "default"
    message = str(payload.get("message", "")).strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    save_message(session_id, "user", message)

    tool_results: list[str] = []

    memory_text = extract_memory_instruction(message)
    if memory_text:
        add_memory(session_id, memory_text)
        tool_results.append(f"Saved memory: {memory_text}")

    calc_result = maybe_calculate(message)
    if calc_result:
        tool_results.append(f"Calculator: {calc_result}")

    url_result = maybe_url_summary(message)
    if url_result:
        tool_results.append(url_result)

    search_attempt = maybe_search(message, auto_search=not tool_results)
    if search_attempt:
        tool_results.append(format_search_answer(search_attempt))

    if ENABLE_LLM and OPENAI_API_KEY:
        prompt = build_context(session_id, message, tool_results)
        try:
            assistant = call_openai(prompt)
        except Exception:
            assistant = deterministic_reply(message, tool_results)
    else:
        assistant = deterministic_reply(message, tool_results)

    save_message(session_id, "assistant", assistant)
    return JSONResponse(
        {
            "reply": assistant,
            "session_id": session_id,
            "tools": tool_results,
            "mode": "verified" if STRICT_MODE else "hybrid",
            "llm_enabled": bool(ENABLE_LLM and OPENAI_API_KEY),
        }
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)
