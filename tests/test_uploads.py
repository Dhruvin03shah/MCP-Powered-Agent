"""Exercise the browser upload endpoint with temporary local data."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx
from frontend import api
import server


class UploadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.notes = Path(tmp.name).resolve()
        self.folder = self.notes / "uploads"
        for change in (patch.object(server, "NOTES", self.notes), patch.object(api, "UPLOADS", self.folder)):
            change.start()
            self.addCleanup(change.stop)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app),
                                        base_url="http://127.0.0.1")
        self.addAsyncCleanup(self.client.aclose)

    async def upload(self, name, data, **headers):
        return await self.client.post("/api/uploads", params={"name":name}, content=data,
                                      headers={"Content-Type":"application/octet-stream", **headers})

    async def test_searchable_duplicates(self):
        for data in (b"my comet test", b"second comet"):
            result = await self.upload("work & study.MD", data)
            self.assertEqual(result.status_code, 201)
            self.assertTrue(result.json()["searchable"])
        self.assertEqual(server.search_notes("comet").count("work & study.MD:"), 2)
        with patch.dict(os.environ, {"MCP_SAMPLE_NOTES_ONLY":"1"}):
            self.assertEqual(server.search_notes("comet"), "No matching notes.")

    async def test_other_files(self):
        for name, data in (("photo.png",b"\x89PNGsample"), ("program.exe",b"sample"),
                           ("broken.txt", b"sample\xff"), ("empty",b"")):
            response = await self.upload(name, data)
            self.assertFalse(response.json()["searchable"])
            saved, = self.folder.glob("*-" + name + ".upload")
            self.assertEqual(saved.read_bytes(), data)
        self.assertEqual(server.search_notes("sample"), "No matching notes.")

    async def test_paths_and_origin(self):
        for name in ("../escape.txt", "file:stream", "C:\\test", ""):
            self.assertEqual((await self.upload(name,b"data")).status_code,400)
        self.assertEqual((await self.upload("note.txt",b"data", Origin="https://example.invalid")).status_code,403)
        self.assertFalse(self.folder.exists())
