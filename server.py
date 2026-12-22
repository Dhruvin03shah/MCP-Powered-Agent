"""Read-only tools. Standard output belongs to MCP."""
from email.utils import parsedate_to_datetime
from functools import lru_cache
import json
import logging
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

import httpx
from dotenv import dotenv_values
from mcp.server.fastmcp import FastMCP

from gmail_messages import read_email, send_email

logging.basicConfig(stream=sys.stderr, level=logging.INFO)
mcp = FastMCP("Portfolio research")
ROOT = Path(__file__).resolve().parent
NOTES = ROOT / "notes"
TAVILY_API_KEY = (
    os.getenv("TAVILY_API_KEY") or dotenv_values(ROOT / ".env").get("TAVILY_API_KEY") or ""
).strip()


@mcp.tool()
def search_notes(query: str) -> str:
    """Find a literal keyword or phrase in local notes and uploaded text files. Return up to 15 matching lines with filenames."""
    term = query.strip().casefold()
    if not term:
        return "Error: enter a keyword."
    hits = []
    uploads = NOTES / "uploads"
    files = sorted(NOTES.glob("*.md"))
    if not os.getenv("MCP_SAMPLE_NOTES_ONLY") and uploads.resolve() == uploads:
        files.extend(sorted(uploads.glob("*.note")))
    for file in files:
        if file.is_symlink() or not file.is_file():
            continue
        uploaded = file.parent == uploads
        name = file.stem.partition("-")[2] if uploaded else file.name
        try:
            with file.open(encoding="utf-8-sig") as lines:
                for line in lines:
                    index = line.casefold().find(term)
                    if index >= 0:
                        start = max(0, index - 80)
                        hits.append(f"{name}: {line[start:start+240].rstrip()}")
                        if len(hits) == 15:
                            return "\n".join(hits)
        except (OSError, UnicodeError):
            if not uploaded:
                return "Error: cannot read the notes."
    return "\n".join(hits) or "No matching notes."


def valid_repo(repo):
    return re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo) and repo.split("/")[1] not in (".", "..")


def network_error(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (403, 429):
            return f"Error: HTTP {code}, access blocked or rate limited. Try again later."
        return f"Error: HTTP {code}. Check the public resource and spelling."
    return "Error: network request failed or timed out."


@mcp.tool()
def read_github_file(repo: str, path: str = "README.md") -> str:
    """Read a text file from a public owner/repo on its default branch. Defaults to README.md."""
    if not valid_repo(repo) or any(p in ("", ".", "..") for p in path.split("/")):
        return "Error: use owner/repo and a relative file path."
    url = f"https://raw.githubusercontent.com/{repo}/HEAD/{quote(path)}"
    try:
        with httpx.stream("GET", url, timeout=12) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes(4096):
                data.extend(chunk)
                if len(data) > 12000:
                    break
            if b"\x00" in data:
                return "Error: expected a text file."
            body = data.decode("utf-8", errors="replace")
            return body[:4000] + ("\n[truncated]" if len(body) > 4000 else "")
    except httpx.HTTPError as exc:
        return network_error(exc)


@mcp.tool()
def list_repo_files(repo: str) -> str:
    """List top-level files and directories in a public GitHub owner/repo without reading file contents."""
    if not valid_repo(repo):
        return "Error: use owner/repo."
    try:
        response = httpx.get(f"https://api.github.com/repos/{repo}/contents", timeout=12)
        response.raise_for_status()
        entries = response.json()
        lines = [item["name"] + ("/" if item["type"] == "dir" else "")
                 for item in entries[:60]]
        if len(entries) > 60:
            lines.append("[truncated]")
        return "\n".join(lines)[:3000] or "Empty repository."
    except httpx.HTTPError as exc:
        return network_error(exc)
    except (ValueError, TypeError, KeyError):
        return "Error: unexpected GitHub response."


def tavily_results(query: str) -> list[str]:
    """Return ranked title/snippet/URL blocks for the agent's source labels."""
    payload = {
        "query": query,
        "search_depth": "basic",
        "auto_parameters": False,
        "max_results": 5,
        "include_published_date": True,
        "include_answer": False,
        "include_raw_content": False,
    }
    for attempt in range(2):
        response = httpx.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {TAVILY_API_KEY}"},
            json=payload, timeout=12,
        )
        if response.status_code != 429 or attempt:
            break
        delay = response.headers.get("retry-after", "2")
        if not delay.isdigit() or int(delay) > 5:
            break
        time.sleep(max(1, int(delay)))
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ValueError("Unexpected Tavily response")

    blocks = []
    seen = set()
    for item in data["results"]:
        if not isinstance(item, dict):
            continue
        title, snippet, url = (item.get(field) for field in ("title", "content", "url"))
        if not all(isinstance(s, str) and s.strip() for s in (title, snippet, url)):
            continue
        if url.rstrip("/") in seen or len(url) > 500 or re.search(r'[\s<>\\]', url):
            continue
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
                continue
        except ValueError:
            continue
        seen.add(url.rstrip("/"))
        title = " ".join(title.split())[:120]
        snippet = " ".join(snippet.split())[:320]
        published = item.get("published_date")
        if isinstance(published, str) and published.strip():
            title += f" (published {' '.join(published.split())[:40]})"
        blocks.append(f"{title}\n{snippet}\n{url}")
    return blocks


@lru_cache(maxsize=1)
def openai_releases(interval):
    """Get dated public announcements from the publisher's feed. Cache for one time bucket."""
    response = httpx.get("https://openai.com/news/rss.xml", timeout=5)
    response.raise_for_status()
    items = []
    for post in ElementTree.fromstring(response.content).findall("./channel/item")[:150]:
        title = " ".join(post.findtext("title", "").split())
        link = post.findtext("link", "")
        if (post.findtext("category") not in ("Release", "Product")
                or not re.search(r"\bGPT\b|\bmodel[s]?\b", title, re.I)
                or not link.startswith("https://openai.com/index/")):
            continue
        published = parsedate_to_datetime(post.findtext("pubDate", "")).date()
        summary = " ".join(re.sub(r"<[^>]*>", " ", post.findtext("description", "")).split())[:220]
        items.append(f"OpenAI announcement ({published}): {title}\n{summary or title}\n{link}")
        if len(items) == 3:
            break
    return items


@mcp.tool()
def search_web(query: str) -> str:
    """Search public sources via Tavily for facts outside notes and GitHub. Use a short query for up to five snippets and URLs."""
    query = query.strip()
    if not query:
        return "Error: enter a search query."
    if not TAVILY_API_KEY:
        return "Error: set TAVILY_API_KEY in the project's .env file and restart the MCP server."
    if len(query) > 400:
        return "Error: shorten the search query to 400 characters or fewer."
    releases = []
    if (re.search(r"\bopen\s?ai\b", query, re.I)
            and re.search(r"\b(models?|gpt)\b", query, re.I)
            and re.search(r"\b(latest|newest|new|recent|releases?|released|announcements?)\b", query, re.I)
            and "site:" not in query.lower()):
        try:
            releases = openai_releases(int(time.time() // 900))
        except (httpx.HTTPError, ElementTree.ParseError, ValueError, TypeError, OverflowError):
            logging.info("Publisher feed unavailable, using search results.")
    try:
        results = tavily_results(query)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code in (401, 403):
            error = "Tavily authentication failed. Check TAVILY_API_KEY."
        elif code in (432, 433):
            error = "Tavily usage limit reached. Check the account quota."
        elif code == 429:
            error = "Tavily rate limit reached. Try again later."
        else:
            error = f"Tavily search failed (HTTP {code})."
    except httpx.HTTPError:
        error = "Tavily network request failed or timed out."
    except ValueError:
        error = "Unexpected Tavily response."
    else:
        # Keep the dated announcements and skip duplicate links in Tavily's results.
        links = {item.rsplit("\n", 1)[-1].rstrip("/") for item in releases}
        combined = releases + [item for item in results if item.rsplit("\n", 1)[-1].rstrip("/") not in links]
        return "\n\n".join(combined[:5]) or "Error: Tavily returned no usable results."

    logging.warning("%s", error)
    return "\n\n".join(releases) or f"Error: {error}"


@mcp.tool()
def search_emails(query: str) -> str:
    """Search the connected test Gmail account. Use Gmail syntax such as in:inbox,
    is:unread, from:sender@example.com or subject:internship. Returns up to five
    matches with ID, sender, subject and date only. No bodies, attachments or sending."""
    query = query.strip()
    if not query or len(query) > 400:
        return "Error: enter a Gmail search query of 1 to 400 characters."
    try:
        from gmail_auth import gmail_service, GmailAuthError, HttpError
    except ImportError:
        return "Error: install the Gmail libraries listed in README.md."

    try:
        with gmail_service() as service:
            messages = service.users().messages()
            page = messages.list(userId="me", q=query, maxResults=5,
                                 fields="messages(id)").execute()
            hits = []
            for item in page.get("messages", [])[:5]:
                message = messages.get(
                    userId="me", id=item["id"], format="metadata",
                    metadataHeaders=["From", "Subject", "Date"],
                    fields="payload(headers(name,value))",
                ).execute()
                headers = {h["name"].lower(): " ".join(h["value"].split())
                           for h in message.get("payload", {}).get("headers", [])}
                hits.append({"id": item["id"], "from": headers.get("from", "")[:140],
                             "subject": headers.get("subject", "(no subject)")[:180],
                             "date": headers.get("date", "")[:64]})
            return json.dumps(hits, ensure_ascii=False, indent=2) if hits else "No matching emails."
    except GmailAuthError as exc:
        return f"Error: {exc}"
    except HttpError as exc:
        if exc.resp.status in (401, 403):
            return "Error: Gmail access denied. Check the Gmail API and run Connect Gmail.cmd."
        return f"Error: Gmail search failed (HTTP {exc.resp.status})."
    except Exception:
        # Google exceptions may include URLs containing queries or message IDs.
        return "Error: Gmail search unavailable. Check your connection and Gmail sign-in."


mcp.tool()(read_email)
mcp.tool()(send_email)


if __name__ == "__main__":
    mcp.run(transport="stdio")
