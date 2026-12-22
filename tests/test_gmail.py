"""No real mailbox, delivery, LLM or chat database in these tests."""
import asyncio
import base64
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx
from frontend import api
import agent
import gmail_auth as auth
from tests import reply


class ApprovalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        key = patch.object(api.gmail_auth, "account_key", return_value=b"fake-account")
        self.key = key.start()
        self.addCleanup(key.stop)

    async def test_connection_and_disconnect(self):
        origin = "http://127.0.0.1"
        api.app.state.gmail_lock = asyncio.Lock()
        api.app.state.pending = {}
        with (TemporaryDirectory() as folder,
              patch.object(api.gmail_auth, "TOKEN", Path(folder)/"token.json") as token,
              patch.object(api.gmail_auth, "gmail_service") as service):
            get = service.return_value.__enter__.return_value.users.return_value.getProfile
            get.return_value.execute.return_value = {"emailAddress":"sample@example.invalid"}
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app),
                                         base_url=origin, headers={"Origin":origin}) as client:
                self.assertFalse((await client.get("/api/gmail")).json()["connected"])
                service.assert_not_called()
                response = await client.post("/api/gmail/connect", json={})
                self.assertEqual(response.json()["email"], "sample@example.invalid")
                service.assert_called_once_with(interactive=True, reconnect=True)
                token.write_text("sample")
                self.assertTrue((await client.get("/api/gmail")).json()["connected"])
                api.preview(dict(to="demo@example.invalid", subject="Demo", body="First"))
                self.assertEqual((await client.post("/api/gmail/disconnect", json={},
                    headers={"Origin":"https://example.invalid"})).status_code, 403)
                self.assertTrue(token.exists())
                self.assertFalse((await client.post("/api/gmail/disconnect", json={})).json()["connected"])
                self.assertFalse(token.exists())
                self.assertFalse(api.app.state.pending)

    async def test_edit_and_account_switch(self):
        origin = "http://127.0.0.1"
        api.app.state.pending = {}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app),
                                     base_url=origin, headers={"Origin":origin}) as client:
            draft = api.preview(dict(to="demo@example.invalid", subject="Demo", body="First"))
            edited = (await client.post("/api/email/revise", json={**draft, "body":"Second"})).json()
            self.assertNotEqual(draft["ticket"], edited["ticket"])
            with patch.object(api, "deliver") as send:
                async def approve(d):
                    return await client.post("/api/email/decision", json={"ticket":d["ticket"], "approve":True})
                self.assertEqual((await approve(draft)).status_code, 410)
                self.assertEqual((await approve(edited)).json()["status"], "sent")
                self.assertEqual(send.call_args.args[0].body, "Second")
                other = api.preview(dict(to="demo@example.invalid", subject="Demo", body="Third"))
                self.key.return_value = b"other"
                self.assertEqual((await approve(other)).json()["status"], "failed")
                send.assert_called_once()

    async def test_exact_message_only_once(self):
        origin = "http://127.0.0.1"
        draft = dict(to="demo@example.invalid", subject="Demo", body="Hello\nTest")
        api.app.state.pending = {}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app),
                                     base_url=origin, headers={"Origin":origin}) as client:
            url = "/api/email/decision"
            with patch("gmail_messages.gmail_service") as service:
                messages = service.return_value.__enter__.return_value.users.return_value.messages.return_value
                send = messages.send
                send.return_value.execute.return_value = {"id":"demo"}
                ticket = api.preview(draft)["ticket"]
                decision = {"ticket":ticket, "approve":True}
                self.assertEqual((await client.post(url, json={**decision, "body":"edited"})).status_code, 422)
                self.assertEqual((await client.post(url, json=decision, headers={"Origin":"https://example.invalid"})).status_code, 403)
                self.assertEqual((await client.post(url, json={**decision,"approve":False})).status_code, 200)
                self.assertEqual((await client.post(url, json=decision)).status_code, 410)
                ticket = api.preview(draft)["ticket"]
                api.app.state.pending[ticket] = (0, None)
                self.assertEqual((await client.post(url, json=dict(decision,ticket=ticket))).status_code, 410)
                service.assert_not_called()
                decision["ticket"] = api.preview(draft)["ticket"]
                replies = await asyncio.gather(*(client.post(url, json=decision) for _ in range(2)))
                self.assertEqual(sorted(r.status_code for r in replies), [200,410])
                send.assert_called_once()
                send.return_value.execute.assert_called_once_with(num_retries=0)
                raw = send.call_args.kwargs["body"]["raw"]
                msg = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))
                self.assertEqual(str(msg["To"]), draft["to"])
                self.assertEqual(msg["Subject"], draft["subject"])
                self.assertEqual(msg.get_content().replace("\r\n","\n").rstrip(), draft["body"])
                decision["ticket"] = api.preview(draft)["ticket"]
                send.return_value.execute.side_effect = TimeoutError()
                self.assertEqual((await client.post(url, json=decision)).status_code, 502)
                self.assertEqual((await client.post(url, json=decision)).status_code, 410)
                self.assertEqual(send.call_count, 2)

    async def test_search_then_read(self):
        defs = [{"function":{"name":name,"parameters":{"properties":{key:{}}}}}
                for name,key in [("search_emails","query"),("read_email","message_id"),("search_web","query")]]
        turns = [(reply(tool=("search_emails", {"query":"in:inbox"})), "groq"),
                 (reply(tool=("read_email", {"message_id":"a1"})), "groq"),
                 (reply("Demo message"),"groq")]
        responses = [json.dumps([{"id":"a1"}]), json.dumps({"body":"Demo message"})]
        with (patch.object(agent,"chat",side_effect=turns) as chat,
              patch.object(agent,"call_tool",side_effect=responses) as call):
            result = await agent.run("Summarize the latest inbox message", None, defs)
        self.assertEqual(result.tools, ["search_emails","read_email"])
        self.assertEqual(result.answer, "Demo message")
        self.assertEqual(chat.call_args_list[1].kwargs["tools"], [defs[1]])
        self.assertIsNone(chat.call_args.kwargs["tools"])
        self.assertEqual(call.await_count, 2)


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
