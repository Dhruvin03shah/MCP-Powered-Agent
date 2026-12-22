"""Exercise OAuth and refresh with fake data only."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import gmail_auth as auth


class GmailAuthTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.token = root / "token.json"
        client = root / "credentials.json"
        client.write_text(json.dumps({"installed": {"client_id": "sample"}}))
        files = patch.multiple(auth, CLIENT=client, TOKEN=self.token)
        files.start()
        self.addCleanup(files.stop)
        self.creds = auth.Credentials("fake", refresh_token="refresh", client_id="sample",
            client_secret="example", token_uri="https://example.invalid", scopes=auth.SCOPES)

    def test_noninteractive(self):
        with patch.object(auth, "InstalledAppFlow") as flow:
            with self.assertRaises(auth.GmailAuthError):
                auth.gmail_service()
            flow.from_client_config.assert_not_called()

    def test_sign_in_and_reuse(self):
        self.creds.expiry = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)
        with patch.object(auth.InstalledAppFlow, "from_client_config") as flow:
            login = flow.return_value.run_local_server
            login.return_value = self.creds
            auth.credentials(interactive=True)
            self.assertEqual(login.call_args.kwargs["host"], "127.0.0.1")
            self.assertEqual(auth.credentials().token, "fake")
            login.assert_called_once()

    def test_refresh(self):
        auth.save_token(self.creds)
        with patch.object(auth.Credentials, "refresh", autospec=True) as refresh:
            refresh.side_effect = lambda creds, request: setattr(creds, "token", "renewed")
            auth.credentials()
            refresh.assert_called_once()
        self.assertEqual(json.loads(self.token.read_text())["token"], "renewed")

    def test_revoked_refresh(self):
        auth.save_token(self.creds)
        with patch.object(auth.Credentials, "refresh", side_effect=auth.RefreshError("expired")):
            with self.assertRaises(auth.GmailAuthError):
                auth.credentials()

    def test_incomplete_grant(self):
        with patch.object(auth.InstalledAppFlow, "from_client_config") as flow:
            flow.return_value.run_local_server.return_value = auth.Credentials("fake")
            with self.assertRaises(auth.GmailAuthError):
                auth.credentials(interactive=True)
            self.assertFalse(self.token.exists())
