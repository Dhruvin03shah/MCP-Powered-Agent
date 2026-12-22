"""Google Desktop OAuth. Run directly to connect, import gmail_service to reuse."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from oauthlib.oauth2 import AccessDeniedError

ROOT = Path(__file__).resolve().parent
CLIENT = ROOT / "credentials.json"
TOKEN = ROOT / "token.json"
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly",
          "https://www.googleapis.com/auth/gmail.send"]


class GmailAuthError(Exception):
    """Safe to display without exposing OAuth response details."""


def account_key(creds=None):
    """Private session marker. A changed account invalidates outstanding approvals."""
    try:
        if creds is None:
            creds = Credentials.from_authorized_user_file(str(TOKEN))
        return sha256(creds.refresh_token.encode()).digest() if creds.refresh_token else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def save_token(creds):
    # Keep the previous token intact if writing the new one fails.
    with NamedTemporaryFile(dir=TOKEN.parent, prefix="token.json.", suffix=".tmp",
                            mode="w", encoding="utf-8", delete=False) as temp:
        path = Path(temp.name)
        try:
            temp.write(creds.to_json())
        except Exception:
            temp.close()
            path.unlink(missing_ok=True)
            raise
    try:
        path.replace(TOKEN)
    finally:
        path.unlink(missing_ok=True)


def credentials(*, interactive=False, reconnect=False):
    try:
        config = json.loads(CLIENT.read_text(encoding="utf-8-sig"))
        client_id = config["installed"]["client_id"]
    except (OSError, ValueError, KeyError, TypeError):
        raise GmailAuthError("Check the Desktop OAuth credentials.json beside gmail_auth.py.") from None

    if TOKEN.exists() and not reconnect:
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN))
            if (creds.client_id == client_id and creds.refresh_token
                    and set(creds.scopes or []) == set(SCOPES)):
                if not creds.valid:
                    original = account_key(creds)
                    creds.refresh(Request())
                    if original != account_key():
                        raise GmailAuthError("Account changed. Reconnect Gmail.")
                    save_token(creds)
                return creds
        except (ValueError, TypeError, KeyError, RefreshError):
            pass  # Reauthorize only in the dedicated interactive launcher.

    if not interactive:
        raise GmailAuthError("Sign in using Connect Gmail.cmd before using Gmail.")
    flow = InstalledAppFlow.from_client_config(config, SCOPES, autogenerate_code_verifier=True)
    creds = flow.run_local_server(
        host="127.0.0.1", port=0, timeout_seconds=300, prompt="select_account consent",
        access_type="offline", authorization_prompt_message=None,
        success_message="Google returned your response. Check the Gmail connection result in the app.",
    )
    if not creds.refresh_token or not creds.valid or not creds.has_scopes(SCOPES):
        raise GmailAuthError("Google did not grant offline access and both Gmail permissions.")
    save_token(creds)
    return creds


def gmail_service(*, expected_account=None, **options):
    """The default path never opens a browser or prints to MCP stdout."""
    creds = credentials(**options)
    if expected_account is not None and account_key(creds) != expected_account:
        raise GmailAuthError("The approved Gmail account changed.")
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reconnect", action="store_true", help="Choose a test account again")
    parser.add_argument("--check", action="store_true", help="Verify an existing sign-in without a browser")
    args = parser.parse_args()
    if args.check and args.reconnect:
        parser.error("Choose either --check or --reconnect.")
    try:
        with gmail_service(interactive=not args.check, reconnect=args.reconnect) as service:
            profile = service.users().getProfile(userId="me", fields="emailAddress").execute()
            if not profile.get("emailAddress"):
                raise GmailAuthError("Google returned no Gmail profile.")
    except GmailAuthError as exc:
        return str(exc)
    except WSGITimeoutError:
        return "Google sign-in timed out. Open Connect Gmail.cmd to try again."
    except AccessDeniedError:
        return "Access denied. Check Audience > Test users and sign in with the test account."
    except HttpError as exc:
        return f"Gmail profile check failed (HTTP {exc.resp.status}). Check the Gmail API and permissions."
    except Exception as exc:
        # OAuth exceptions may contain the callback URL, authorization code or tokens.
        return f"Gmail connection failed ({type(exc).__name__}). Check the network and Google consent."
    print("Gmail connected. Profile check passed. No messages were read or sent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
