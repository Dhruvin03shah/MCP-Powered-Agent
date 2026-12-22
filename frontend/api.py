"""Local browser interface. Run with python -m frontend.api from the project root."""
import asyncio
import codecs
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
import json
import os
import re
from pathlib import Path
import subprocess
import secrets
import time
import sys
from typing import Literal
from uuid import UUID
import gmail_auth

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool
from gmail_messages import Draft, deliver
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

import agent
import eval as benchmark
from evaluation.metrics import report
from llm import configured, ENDPOINTS
from frontend import store

ROOT = Path(__file__).resolve().parent
UPLOADS = ROOT.parent / "notes" / "uploads"
PORT = 8765


@asynccontextmanager
async def lifespan(app):
    store.setup()
    async with agent.connect() as (session, definitions):
        app.state.session = session
        app.state.tools = definitions
        app.state.pending = {}
        app.state.gmail_lock = asyncio.Lock()
        app.state.evaluation = None
        app.state.checks = asyncio.Lock()
        app.state.last_checks = []
        app.state.eval_error = ""
        try:
            yield
        finally:
            if evaluating():
                app.state.pause.set()
                await app.state.evaluation


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if (origin and origin != str(request.base_url).rstrip("/")) or request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Use the local application."}, status_code=403)
    if request.method in {"POST", "PATCH"}:
        expected = "application/octet-stream" if request.url.path == "/api/uploads" else "application/json"
        if request.headers.get("content-type", "").split(";")[0] != expected:
            return JSONResponse({"detail": "Unexpected content type."}, status_code=415)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
        "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/api/uploads", status_code=201)
async def upload(request: Request, name: str):
    """Save raw bytes outside the web root. Only publish complete files to notes search."""
    if not name.strip() or name in {".", ".."} or re.search(r'[/\\:\x00-\x1f]', name):
        raise HTTPException(400, "Choose a valid filename.")
    suffix = Path(name).suffix.lower()
    searchable = suffix in {".txt", ".md", ".markdown", ".csv", ".tsv", ".log"}
    # An opaque prefix prevents collisions and Windows device names. Never execute uploads.
    safe = re.sub(r'[<>\"|?*\u202a-\u202e\u2066-\u2069]', "_", name)
    if len(safe) > 100:
        safe = safe[:80] + safe[-20:]
    if len(safe.encode("utf-8")) > 210:
        safe = safe[:32] + safe[-20:]
    key = secrets.token_hex(12)
    temp = UPLOADS / (key + ".part")
    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    size = 0
    created = False
    try:
        if UPLOADS.resolve() != UPLOADS:
            raise HTTPException(400, "The uploads folder must be local to this project.")
        UPLOADS.mkdir(parents=True, exist_ok=True)
        with temp.open("xb") as output:
            created = True
            async for chunk in request.stream():
                if searchable:
                    try:
                        searchable = "\x00" not in decoder.decode(chunk, final=not chunk)
                    except UnicodeDecodeError:
                        searchable = False
                await asyncio.to_thread(output.write, chunk)
                size += len(chunk)
        searchable = searchable and size > 0
        ending = ".note" if searchable else ".upload"
        temp.rename(UPLOADS / (key + "-" + safe + ending))
    except OSError:
        raise HTTPException(507, "Could not save the file. Check disk space and folder permissions.") from None
    finally:
        if created:
            temp.unlink(missing_ok=True)
    return {"name": name, "searchable": searchable, "size": size}


class Question(BaseModel):
    chat_id: UUID
    question: str = Field(min_length=1, max_length=6000)
    provider: Literal["auto", "groq", "gemini"] = "auto"
    tools: list[str] | None = None


class ToolRequest(BaseModel):
    name: str
    arguments: dict[str, str]


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=100)


@app.get("/api/status")
async def status():
    return {"app": "mcp-agent", "tools": [d["function"] for d in app.state.tools],
            "models": {p: os.getenv(p.upper() + "_MODEL") for p in ENDPOINTS if configured(p)}}


@app.get("/api/chats")
def chats():
    return store.chats()


@app.get("/api/chats/{chat_id}")
def messages(chat_id: UUID):
    return store.exchanges(str(chat_id))


@app.patch("/api/chats/{chat_id}")
def rename(chat_id: UUID, body: Rename):
    if not body.title.strip():
        raise HTTPException(422, "Enter a title.")
    store.rename(str(chat_id), body.title.strip())
    return store.chats()


@app.delete("/api/chats/{chat_id}")
def delete(chat_id: UUID):
    store.delete(str(chat_id))
    return store.chats()


@app.get("/api/analytics")
def analytics():
    metrics = store.metrics()
    try:
        runs = benchmark.load_runs()
        if runs:
            rows = runs[-1]["rows"]
            grades = [r["correct"] for r in rows if r["correct"] is not None]
            metrics["benchmark"] = {"count": len(rows), "graded": len(grades), "correct": sum(grades)}
    except (OSError, ValueError):
        pass
    return metrics


class Evaluation(BaseModel):
    provider: Literal["groq", "gemini", "auto"] = "auto"
    mode: Literal["controlled", "live", "gmail"] = "controlled"
    delay: int = Field(default=3, ge=1, le=300)
    resume: str | None = None


class Verdict(BaseModel):
    correct: bool | None


def evaluating():
    job = app.state.evaluation
    return job is not None and not job.done()


def run_label(item):
    return {k: item[k] for k in ("id", "created", "status", "total", "config")} | {"count": len(item["rows"])}


@app.get("/api/evaluations")
def evaluations(run_id: str | None = None):
    try:
        runs = benchmark.load_runs()
        if not evaluating() and any(r["status"] == "running" for r in runs):
            try:
                with benchmark.writer():
                    for r in runs:
                        if r["status"] == "running":
                            r.update(status="paused", message="Interrupted before the next result was saved.")
            except ValueError:
                pass  # An active CLI job owns the lock.
        item = benchmark.select_run(runs, run_id) if runs else None
        if item and item["status"] == "paused" and item["fingerprint"] != benchmark.fingerprint():
            item.update(status="archived", message="Earlier benchmark version. Start a new run for this version.")
        return {"runs": [run_label(r) for r in reversed(runs)],
                "selected": item, "report": report(item["rows"], item["interruptions"]) if item else None,
                "active": evaluating(), "pausing": evaluating() and app.state.pause.is_set(),
                "error": app.state.eval_error,
                "total": len(benchmark.read_tasks()), "gmail_total": len(benchmark.cases("gmail")),
                "checks": app.state.last_checks}
    except (ValueError, OSError) as exc:
        raise HTTPException(400, "Could not load the selected evaluation.") from exc


@app.post("/api/evaluations/checks")
async def check_evaluation():
    """Run mocks and local MCP checks in a separate process from the chat session."""
    if app.state.checks.locked():
        raise HTTPException(409, "Checks are already running.")
    async with app.state.checks:
        try:
            proc = await asyncio.to_thread(
                subprocess.run, [sys.executable, "-B", "test_eval.py", "--json"],
                cwd=ROOT.parent, capture_output=True, timeout=210, encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            app.state.last_checks = json.loads(proc.stdout)
            return app.state.last_checks
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            raise HTTPException(500, "Checks could not finish. Run test_eval.py to see details.") from exc


@app.post("/api/evaluations", status_code=202)
async def start_evaluation(body: Evaluation):
    if evaluating():
        raise HTTPException(409, "An evaluation is already running.")
    try:
        config = benchmark.settings(body.provider, body.mode, body.delay)
        with benchmark.writer():
            benchmark.prepare(config, body.resume)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    app.state.pause = asyncio.Event()
    app.state.eval_error = ""

    async def worker():
        try:
            await benchmark.collect(config, body.resume, stop=app.state.pause)
        except ValueError as exc:
            app.state.eval_error = str(exc)
        except Exception:
            app.state.eval_error = "Evaluation interrupted. Check the server and resume the run."

    app.state.evaluation = asyncio.create_task(worker())
    return {"started": True}


@app.post("/api/evaluations/pause")
async def pause_evaluation():
    if evaluating():
        app.state.pause.set()
    return {"pausing": evaluating()}


@app.patch("/api/evaluations/{run_id}/{index}")
def review_evaluation(run_id: str, index: int, body: Verdict):
    try:
        benchmark.grade_manually(run_id, index, body.correct)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"saved": True}


def mailbox_profile(connect=False):
    if not connect and not gmail_auth.TOKEN.exists():
        return {"connected": False}
    try:
        with gmail_auth.gmail_service(interactive=connect, reconnect=connect) as service:
            profile = service.users().getProfile(userId="me", fields="emailAddress").execute()
            return {"connected": True, "email": profile["emailAddress"]}
    except Exception:
        raise HTTPException(502, "Could not verify Gmail. Check your connection, OAuth permissions and test account.") from None


@app.get("/api/gmail")
async def gmail_status():
    if app.state.gmail_lock.locked():
        return {"connecting": True, "connected": False}
    return await asyncio.to_thread(mailbox_profile)


@app.post("/api/gmail/{action}")
async def gmail_account(action: Literal["connect", "disconnect"], request: Request):
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Use the local application.")
    if app.state.gmail_lock.locked():
        raise HTTPException(409, "Wait for the current Gmail action to finish.")
    async with app.state.gmail_lock:
        app.state.pending.clear()
        if action == "disconnect":
            gmail_auth.TOKEN.unlink(missing_ok=True)
            return {"connected": False}
        return await asyncio.to_thread(mailbox_profile, True)


class Decision(BaseModel, extra="forbid"):
    ticket: str = Field(min_length=32, max_length=80)
    approve: StrictBool


def preview(arguments, exchange=None):
    """Only the browser receives this single-use ticket. Never store it in chat."""
    draft = Draft(**arguments)
    pending = app.state.pending
    now = time.monotonic()
    for key, entry in list(pending.items()):
        if entry[0] <= now:
            pending.pop(key)
    if len(pending) >= 50:
        raise HTTPException(429, "Too many pending drafts. Reject one or wait ten minutes.")
    ticket = secrets.token_urlsafe(32)
    pending[ticket] = (now + 600, draft, gmail_auth.account_key(), exchange)
    asyncio.get_running_loop().call_later(600, pending.pop, ticket, None)
    return {"ticket": ticket, **asdict(draft)}


class Revision(BaseModel, extra="forbid"):
    ticket: str = Field(min_length=32, max_length=80)
    to: str
    subject: str
    body: str


@app.post("/api/email/revise")
async def revise_email(body: Revision, request: Request):
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Use the local application.")
    entry = app.state.pending.get(body.ticket)
    if not entry or entry[0] <= time.monotonic() or entry[2] != gmail_auth.account_key():
        raise HTTPException(410, "This preview expired. Create a new one.")
    fields = body.model_dump(exclude={"ticket"})
    try:
        Draft(**fields)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    app.state.pending.pop(body.ticket)
    return preview(fields, entry[3])


@app.post("/api/email/decision")
async def decide_email(body: Decision, request: Request):
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Review this email in the local browser app.")
    # Consume before any await, including on rejection or uncertain transport failure.
    pending = app.state.pending.pop(body.ticket, None)
    if not pending or pending[0] <= time.monotonic():
        raise HTTPException(410, "This preview expired or was already handled. Check Sent before retrying.")
    def outcome(status, message):
        if pending[3] is not None:
            store.email_outcome(pending[3], status, message)
        return {"status":status, "message":message}

    if not body.approve:
        return outcome("rejected", "Rejected. No email was sent.")
    if not pending[2] or pending[2] != gmail_auth.account_key():
        return outcome("failed", "Gmail account changed or disconnected. No email was sent.")
    try:
        await asyncio.to_thread(deliver, pending[1], pending[2])
    except Exception:
        outcome("failed", "Send unconfirmed. Check Gmail Sent before retrying.")
        raise HTTPException(502, "Could not confirm delivery. Check Gmail Sent before trying again.") from None
    return outcome("sent", "Sent. Gmail accepted the message.")


@app.post("/api/tool")
async def test_tool(body: ToolRequest):
    available = {d["function"]["name"] for d in app.state.tools}
    if body.name not in available or any(len(value) > (6000 if key == "body" else 1500)
                                         for key, value in body.arguments.items()):
        raise HTTPException(422, "Check the tool name and inputs.")
    if body.name == "send_email" and set(body.arguments) != {"to", "subject", "body"}:
        raise HTTPException(422, "Provide a recipient, subject and body.")
    text = await agent.call_tool(app.state.session, body.name, body.arguments)
    data = {"output": text, "error": text.startswith("Error:")}
    if body.name == "send_email" and not data["error"]:
        data["preview"] = preview(body.arguments)
    return data


def recent_context(chat_id):
    history = []
    for item in store.exchanges(chat_id)[-6:]:
        if not item["error"]:
            history.extend([{"role": "user", "content": item["question"][:1500]},
                            {"role": "assistant", "content": item["answer"][:2500]}])
    return history


@app.post("/api/chat")
async def chat(body: Question):
    if not body.question.strip():
        raise HTTPException(422, "Enter a question.")
    if body.provider != "auto" and not configured(body.provider):
        raise HTTPException(422, "That provider is not configured.")
    chat_id = str(body.chat_id)
    definitions = [d for d in app.state.tools
                   if body.tools is None or d["function"]["name"] in body.tools]
    context = recent_context(chat_id)
    queue = asyncio.Queue()

    def emit(kind, data):
        packet = json.dumps({"kind": kind, "data": jsonable_encoder(data)})
        queue.put_nowait(f"data: {packet}\n\n")

    async def answer():
        try:
            result = await agent.run(body.question.strip(), app.state.session, definitions,
                                     context=context, provider_mode=body.provider, on_event=emit)
            record = dict(question=body.question.strip(), **asdict(result))
            draft = next((c["arguments"] for step in record["steps"] for c in step["calls"]
                          if c["name"] == "send_email" and c["status"] == "ok"), None)
            exchange = store.save(chat_id, record)
            if draft and not result.error:
                record["preview"] = preview(draft, (chat_id, exchange))
            emit("done", record)
        except Exception:
            emit("failure", "Could not finish this run. Check the MCP server and retry.")
        finally:
            queue.put_nowait(None)

    async def events():
        task = asyncio.create_task(answer())
        try:
            while (packet := await queue.get()) is not None:
                yield packet
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(events(), media_type="text/event-stream")


# Only the built browser bundle is public. Source, chat history and .env stay private.
if (ROOT / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True))

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT, access_log=False)
