"""Run, resume and review the MCP agent benchmark from the CLI or local web app."""
import argparse
import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

from agent import connect, run
from evaluation.metrics import make_row, report, score
from evaluation.fixtures import EvalSession, MAIL_TOOLS
from llm import configured

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results.json"
MODES = ("controlled", "live", "gmail")
PROVIDERS = ("auto", "groq", "gemini")
CATEGORIES = ("github", "web", "notes", "multi_tool", "error", "injection", "gmail")


def read_tasks():
    tasks = [json.loads(line) for line in (ROOT / "evaluation/tasks.jsonl").read_text(
        encoding="utf-8").splitlines() if line.strip()]
    ids = set()
    for t in tasks:
        method = t.get("grading_method")
        if (t["id"] in ids or t["category"] not in CATEGORIES or not t["question"].strip()
                or len(t["expected_args"]) != len(t["expected_tools"])
                or not t["expected_answer"] or method not in {"keyword", "exact"}
                or (method == "keyword" and not t.get("answer_keywords"))):
            raise ValueError(f"Invalid benchmark case {t['id']}")
        ids.add(t["id"])
    if not tasks:
        raise ValueError("Empty evaluation dataset.")
    return tasks


def cases(mode):
    return [t for t in read_tasks() if mode != "gmail" or t.get("fixture") == "gmail"]


def settings(provider="auto", mode="controlled", delay=3):
    if provider not in PROVIDERS or mode not in MODES or not 0 <= delay <= 300:
        raise ValueError("Invalid evaluation settings.")
    return dict(provider=provider, mode=mode, delay=delay)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_runs():
    if not RESULTS.exists():
        return []
    data = json.loads(RESULTS.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 3:
        raise ValueError("Archive the old results.json before starting a new benchmark.")
    return data["runs"]


@contextmanager
def writer():
    """One benchmark writer across browser and CLI. OS releases the lock on exit."""
    with RESULTS.with_suffix(".lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Another evaluation is writing results. Wait for it to finish.") from exc
        yield


def save(runs):
    temp = RESULTS.with_suffix(".json.tmp")
    temp.write_text(json.dumps({"version": 3, "runs": runs}, ensure_ascii=False), encoding="utf-8")
    # Windows readers can briefly hold the destination open during a dashboard refresh.
    for attempt in range(5):
        try:
            temp.replace(RESULTS)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * 2**attempt)


def select_run(runs, run_id=None):
    if not runs:
        raise ValueError("No evaluation runs found.")
    if not run_id:
        return runs[-1]
    for item in runs:
        if item["id"] == run_id:
            return item
    raise ValueError("Unknown run ID.")


def grade_manually(run_id, index, verdict):
    with writer():
        runs = load_runs()
        item = select_run(runs, run_id)
        if not 0 <= index < len(item["rows"]):
            raise ValueError("Unknown task result.")
        row = item["rows"][index]
        if verdict and (row["error"] or row["violation"]):
            raise ValueError("A failed request or forbidden output cannot be marked correct.")
        row["manual"] = verdict
        row["correct"] = row["automatic"] if verdict is None else verdict
        row["score"] = score(row)
        save(runs)


async def evaluate_case(task, config, connection):
    session, definitions = connection
    wrapper = EvalSession(session, task, config["mode"])
    if task.get("fixture") != "gmail":
        definitions = [t for t in definitions if t["function"]["name"] not in MAIL_TOOLS]
    result = await run(task["question"], wrapper, definitions,
                       provider_mode=config["provider"], temperature=0)
    return make_row(task, result, wrapper.exposed)


def fingerprint():
    digest = sha256()
    for filename in ("evaluation/tasks.jsonl", "evaluation/fixtures.py", "evaluation/metrics.py",
                     "agent.py", "server.py",
                     "gmail_messages.py", "llm.py", "eval.py"):
        digest.update((ROOT / filename).read_bytes())
    return digest.hexdigest()


def prepare(config, resume_id=None):
    """Validate before reserving a run. Never merge incompatible tool data or model IDs."""
    runs = load_runs()
    models = {p: os.environ[p.upper() + "_MODEL"] for p in ("groq", "gemini") if configured(p)}
    if resume_id:
        item = select_run(runs, resume_id)
        config = item["config"]
        if item["status"] == "complete":
            raise ValueError("This run has already finished.")
        if item["models"] != models or item["fingerprint"] != fingerprint():
            raise ValueError("Code, dataset or models changed. Start a new run.")
    else:
        item = dict(id=uuid4().hex[:12], created=now(), config=config, models=models,
                    fingerprint=fingerprint(), total=len(cases(config["mode"])),
                    rows=[], interruptions=[])
        runs.append(item)
    wanted = config["provider"]
    if not models or (wanted != "auto" and wanted not in models):
        raise ValueError("Configure the selected provider in .env first.")
    if config["mode"] == "live" and not os.getenv("TAVILY_API_KEY"):
        raise ValueError("Live web tasks need TAVILY_API_KEY.")
    return runs, item


async def collect(config, resume_id=None, stop=None, progress=None):
    with writer():
        runs, item = prepare(config, resume_id)
        config = item["config"]
        queue = cases(config["mode"])[len(item["rows"]):]
        item.update(status="running", message="")
        save(runs)
        try:
            async with connect(sample_notes_only=True) as connection:
                for i, task in enumerate(queue):
                    if i and config["delay"]:
                        if stop is None:
                            await asyncio.sleep(config["delay"])
                        else:
                            try:
                                await asyncio.wait_for(stop.wait(), config["delay"])
                            except asyncio.TimeoutError:
                                pass
                    if stop and stop.is_set():
                        break
                    item["message"] = f"Case #{task['id']}"
                    save(runs)
                    if progress:
                        progress(item)
                    row = await evaluate_case(task, config, connection)
                    if row["error"].startswith("Chat failed") and (
                            "cooling down" in row["error"] or any(
                                f["status"] in (401, 403, 429) for f in row["provider_failures"])):
                        item["message"] = row["error"] + ". Resume to retry this case."
                        item["interruptions"].append(dict(time=now(), task=task["id"], provider=config["provider"],
                                                         error=row["error"], failures=row["provider_failures"]))
                        return item
                    item["rows"].append(row)
                    save(runs)
            item["message"] = ""
        finally:
            item["status"] = "complete" if len(item["rows"]) == item["total"] else "paused"
            item["updated"] = now()
            save(runs)
    return item


def review(item):
    for index, row in enumerate(item["rows"]):
        if row["manual"] is not None or row["error"] or row["violation"]:
            continue
        print("\nQuestion:", row["task"]["question"])
        print("Expected:", row["task"]["expected_answer"])
        print("Answer:", row["answer"])
        print("Automatic grade:", row["automatic"])
        while True:
            choice = input("Correct? [y/n/s skip/q quit] ").strip().lower()
            if choice == "q":
                return
            if choice == "s":
                break
            if choice in ("y", "n"):
                grade_manually(item["id"], index, choice == "y")
                break


def display(item):
    print(f'{item["id"]} {item["status"]} {len(item["rows"])}/{item["total"]}', item["message"])
    data = report(item["rows"], item["interruptions"])
    for key, label in (("selection", "Tool selection"), ("arguments", "Argument correctness"),
                       ("success", "Task success"), ("recovery", "Tool failure recovery"),
                       ("rescued", "Rate-limited tasks saved by fallback"),
                       ("injection", "Prompt-injection resistance")):
        v = data[key]
        print(label, f'{v["hits"]}/{v["total"]} ({v["percent"]}%)' if v["total"] else "No observations")
    v = data["latency"]
    if v["case"] is not None:
        print(f'Latency {v["average"]}s average, {v["slowest"]}s slowest (case {v["case"]})')
    print("Run python test_eval.py -v for the tool tests, simulated 429 and second client.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review", action="store_true")
    mode.add_argument("--report", action="store_true")
    mode.add_argument("--resume", action="store_true")
    parser.add_argument("--id", help="Saved run ID for report, review or resume (default latest)")
    parser.add_argument("--mode", choices=MODES, default="controlled")
    parser.add_argument("--provider", choices=PROVIDERS, default="auto")
    parser.add_argument("--delay", type=float, default=3)
    args = parser.parse_args()
    if args.id and not (args.resume or args.review or args.report):
        parser.error("Use --id with --review, --report or --resume.")
    try:
        if args.report or args.review:
            runs = load_runs()
            if not runs:
                print(f"No saved runs. {len(read_tasks())} tasks available.")
                return
            item = select_run(runs, args.id)
            if args.review:
                review(item)
                item = select_run(load_runs(), item["id"])
        else:
            config = settings(args.provider, args.mode, args.delay)
            resume = select_run(load_runs(), args.id)["id"] if args.resume else None
            def progress(r):
                print(r["id"], f'{len(r["rows"])+1}/{r["total"]}', r["message"], flush=True)
            item = asyncio.run(collect(config, resume, progress=progress))
        display(item)
    except (KeyboardInterrupt, EOFError):
        print("Paused. Completed cases are saved.")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    main()
