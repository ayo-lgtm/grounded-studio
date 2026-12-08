import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from grounded.creative_video import CreativeVideo, CreativeError
from grounded.policy import EgressError

class CreativeTests(unittest.TestCase):
    def test_disabled(self):
        with patch.dict(os.environ, {"GROUNDED_CREATIVE_ENABLED":"0"}):
            with self.assertRaises(CreativeError):
                CreativeVideo("http://localhost:8188")

    def test_public_refused(self):
        with patch.dict(os.environ, {"GROUNDED_CREATIVE_ENABLED":"1"}):
            with self.assertRaises(EgressError):
                CreativeVideo("https://example.com")

    def test_submit_preserves_template(self):
        with patch.dict(os.environ, {"GROUNDED_CREATIVE_ENABLED":"1"}):
            c = CreativeVideo("http://localhost:8188")
        graph = {"1":{"class_type":"CLIPTextEncode","inputs":{"text":"old"}},
                 "2":{"class_type":"KSampler","inputs":{"seed":1}}}
        job = "12345678-1234-1234-1234-123456789abc"
        with patch.object(c, "_request", return_value=json.dumps({"prompt_id":job}).encode()) as request:
            self.assertEqual(c.submit(graph,prompt_node="1",seed_node="2",prompt="new",seed=42),job)
            self.assertEqual(request.call_args.args[1]["prompt"]["2"]["inputs"]["seed"],42)
        self.assertEqual(graph["1"]["inputs"]["text"],"old")

    def test_download_rejects_traversal(self):
        with patch.dict(os.environ, {"GROUNDED_CREATIVE_ENABLED":"1"}):
            c = CreativeVideo("http://localhost:8188")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CreativeError):
                c.download({"filename":"../bad.mp4","type":"output"}, Path(tmp)/"clip.mp4")

if __name__ == "__main__":
    unittest.main()
