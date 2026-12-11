"""Switching the chat model: only its own .env line changes, and a packed model can be added elsewhere."""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.llm import OllamaChat

spec = importlib.util.spec_from_file_location("model_tool", Path(__file__).resolve().parents[2] / "scripts" / "model.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class ModelSwitchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_only_the_model_line_changes(self):
        env = self.root / ".env"
        env.write_text("HRAG_ENV=dev\nHRAG_CHAT_MODEL=llama3.2\nOTHER=keep me\n", encoding="utf-8")
        tool.use("qwen3.5:9b", env)
        self.assertEqual(env.read_text(encoding="utf-8"), "HRAG_ENV=dev\nHRAG_CHAT_MODEL=qwen3.5:9b\nOTHER=keep me\n")
        self.assertEqual(tool.current(env), "qwen3.5:9b")

    def test_a_packed_model_is_added_with_all_its_files(self):
        here, carried, there = self.root / "here", self.root / "usb", self.root / "there"
        manifest = here / tool.manifest_path("tiny:1b")
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"config": {"digest": "sha256:aa"}, "layers": [{"digest": "sha256:bb"}]}))
        (here / "blobs").mkdir()
        for name in ("sha256-aa", "sha256-bb", "sha256-someone-else"):
            (here / "blobs" / name).write_text(name)
        with mock.patch.dict(os.environ, {"OLLAMA_MODELS": str(here)}):
            tool.pack("tiny:1b", carried)
        with mock.patch.dict(os.environ, {"OLLAMA_MODELS": str(there)}):
            tool.add(carried)
        self.assertEqual(tool.installed(there), ["tiny:1b"])
        self.assertEqual(sorted(p.name for p in (there / "blobs").iterdir()), ["sha256-aa", "sha256-bb"])

    def test_gpt_oss_gets_a_reasoning_level_and_room_to_answer(self):
        sent = lambda model, **kw: json.loads(OllamaChat("http://x", model, **kw)._body([], False))
        self.assertEqual((sent("qwen3.5:9b")["think"], sent("qwen3.5:9b")["options"]["num_predict"]), (False, 350))
        body = sent("gpt-oss:20b")
        self.assertEqual(body["think"], "low")
        self.assertGreater(body["options"]["num_predict"], 350)


if __name__ == "__main__":
    unittest.main()
