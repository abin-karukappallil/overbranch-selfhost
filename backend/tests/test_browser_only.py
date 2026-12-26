import asyncio
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import compiler
import main
import project_storage


class BrowserOnly(unittest.TestCase):
    def test_routes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(project_storage, "UPLOADS_BASE_DIR", Path(tmp)):
            project = Path(tmp, "sample")
            project.mkdir()
            (project / "main.tex").write_text("hello")
            (project / "main.aux").write_text("generated")
            client = TestClient(main.app)
            self.assertEqual(client.post("/api/compile").status_code, 404)
            url = "/api/projects/sample/compile-assets"
            response = client.get(url)
            self.assertEqual(response.status_code, 200, response.text)
            manifest = response.json()
            self.assertEqual([f["path"] for f in manifest["files"]], ["main.tex"])
            data = {"revision": manifest["revision"], "paths": ["main.tex"]}
            archive = client.post(url, json=data)
            self.assertEqual(zipfile.ZipFile(io.BytesIO(archive.content)).read("main.tex"), b"hello")
            (project / "main.tex").write_text("changed")
            self.assertEqual(client.post(url, json=data).status_code, 409)

    def test_verification(self):
        client = TestClient(main.app)
        headers = {"X-OB-Browser": "first"}
        async def verify():
            compiler.browser_id.set("first")
            task = asyncio.create_task(asyncio.to_thread(compiler.compile_latex, "candidate"))
            await asyncio.sleep(.05)
            try:
                url = "/api/browser-tex/verification"
                request = client.get(url, headers=headers).json()
                self.assertEqual(request["source"], "candidate")
                url += "/" + request["id"]
                self.assertEqual(client.post(url, json={}).status_code, 409)
                payload = {"log": "! Undefined control sequence."}
                self.assertEqual(client.post(url, headers=headers, json=payload).status_code, 200)
                self.assertFalse((await task)["success"])
                self.assertEqual(client.post(url, headers=headers, json=payload).status_code, 409)
            finally:
                for item in list(compiler._pending.values()):
                    item[2].set()
        asyncio.run(verify())
