"""Gmail message decoding and plain-text delivery. No approval endpoint is an MCP tool."""
import base64
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import SMTP
from html.parser import HTMLParser
import json
import re

from gmail_auth import gmail_service, GmailAuthError, HttpError


class VisibleText(HTMLParser):
    """Extract text without rendering HTML or loading remote resources."""

    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in {"head", "script", "style"}:
            self.hidden += 1
        if tag in {"br", "p", "div", "tr", "li"}:
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in {"head", "script", "style"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)


def headers(part):
    return {h["name"].lower(): h["value"] for h in part.get("headers", [])}


def text_content(part):
    meta = headers(part)
    if part.get("filename") or meta.get("content-disposition", "").lower().startswith("attachment"):
        return ""
    mime = part.get("mimeType", "").lower()
    if mime.startswith("multipart/"):
        parts = part.get("parts", [])
        if mime == "multipart/alternative":
            for child in sorted(parts, key=lambda p: p.get("mimeType") != "text/plain"):
                if text := text_content(child):
                    return text
            return ""
        return "\n".join(filter(None, map(text_content, parts)))
    if mime not in {"text/plain", "text/html"}:
        return ""
    data = part.get("body", {}).get("data", "")
    raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    content_type = EmailMessage()
    content_type["Content-Type"] = meta.get("content-type", mime)
    try:
        text = raw.decode(content_type.get_content_charset() or "utf-8", errors="replace")
    except LookupError:
        text = raw.decode("utf-8", errors="replace")
    if mime == "text/html":
        parser = VisibleText()
        parser.feed(text)
        parser.close()
        text = "\n".join(line.strip() for line in "".join(parser.text).splitlines() if line.strip())
    return text.strip()


def read_email(message_id: str) -> str:
    """Read a test Gmail message by exact ID supplied by the user or search_emails. Return plain text
    and headers, up to 12000 body characters. No attachments or changes to read status."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", message_id):
        return "Error: provide a valid message ID from search_emails."
    try:
        with gmail_service() as service:
            item = service.users().messages().get(
                userId="me", id=message_id, format="full", fields="payload"
            ).execute()
        payload = item["payload"]
        info = headers(payload)
        body = text_content(payload)
        return json.dumps({
            "id": message_id, "from": info.get("from", "")[:250],
            "date": info.get("date", "")[:100], "subject": info.get("subject", "")[:300],
            "body": body[:12000] or "(No inline text available.)",
            "truncated": len(body) > 12000,
        }, ensure_ascii=False, indent=2)
    except GmailAuthError as exc:
        return f"Error: {exc}"
    except HttpError as exc:
        if exc.resp.status == 404:
            return "Error: message not found. Search Gmail again for the current ID."
        return f"Error: Gmail read failed (HTTP {exc.resp.status})."
    except Exception:
        return "Error: could not retrieve or decode this Gmail message."


@dataclass(frozen=True)
class Draft:
    to: str
    subject: str
    body: str

    def __post_init__(self):
        # Require one bare mailbox. No lists, display names or extra headers.
        if not isinstance(self.to, str) or len(self.to) > 254 or not re.fullmatch(
            r"[a-zA-Z0-9_+%-]+(?:\.[a-zA-Z0-9_+%-]+)*@"
            r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}", self.to
        ):
            raise ValueError("Enter one email address, such as demo@example.com.")
        if not isinstance(self.subject, str) or not self.subject.strip() or len(self.subject) > 200:
            raise ValueError("Enter a subject of 1 to 200 characters.")
        if not isinstance(self.body, str) or not self.body.strip() or len(self.body) > 6000:
            raise ValueError("Enter a message of 1 to 6000 characters.")
        if re.search(r"[\x00-\x1f\x7f]", self.subject) or re.search(
            r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", self.subject + self.body
        ):
            raise ValueError("Remove control characters or extra headers.")


def send_email(to: str, subject: str, body: str) -> str:
    """Prepare one plain-text email for human approval in the local app. Requires
    a user-specified recipient. This call alone never sends. Never claim delivery."""
    try:
        Draft(to, subject, body)
    except ValueError as exc:
        return f"Error: {exc}"
    return "Email prepared for review. Only the browser's Approve and send button can send it."


def deliver(draft: Draft, expected_account: bytes):
    """Called only by the browser approval endpoint. Do not retry uncertain sends."""
    message = EmailMessage(policy=SMTP)
    message["To"] = draft.to
    message["Subject"] = draft.subject
    message.set_content(draft.body)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    with gmail_service(expected_account=expected_account) as service:
        response = service.users().messages().send(
            userId="me", body={"raw": raw}, fields="id"
        ).execute(num_retries=0)
        if not response.get("id"):
            raise RuntimeError("Missing Gmail confirmation.")
