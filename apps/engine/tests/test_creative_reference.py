import json
import os
import unittest
from unittest.mock import patch

from grounded.creative_video import CreativeError, CreativeVideo


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, GROUNDED_CREATIVE_ENABLED="1"):
            self.client = CreativeVideo("http://localhost:8188")
        self.graph = {
            "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "old"}},
            "2": {"class_type": "KSamplerAdvanced", "inputs": {"add_noise": "enable", "noise_seed": 1}},
            "3": {"class_type": "LoadImage", "inputs": {"image": "old.png"}},
        }

    def submit(self, name):
        return self.client.submit(self.graph, prompt_node="1", seed_node="2", image_node="3",
                                  prompt="Turn", seed=42, reference=name)

    def test_advanced_sampler_and_reference(self):
        result = json.dumps({"prompt_id": "12345678-1234-1234-1234-123456789abc"})
        with patch.object(self.client, "_request", return_value=result) as req:
            self.submit("original.png")
            graph = req.call_args.args[1]["prompt"]
            self.assertEqual(graph["2"]["inputs"]["noise_seed"], 42)
            self.assertEqual(graph["3"]["inputs"]["image"], "original.png")
            self.assertEqual(self.graph["3"]["inputs"]["image"], "old.png")
            req.assert_called_once()

    def test_invalid_reference_and_second_stage_refused(self):
        with patch.object(self.client, "_request") as req:
            for name in ("../private.png", "/file.jpg", "https://x/img.png", None):
                with self.assertRaises(CreativeError):
                    self.submit(name)
            self.graph["2"]["inputs"]["add_noise"] = "disable"
            with self.assertRaises(CreativeError):
                self.submit("hero.png")
            req.assert_not_called()
