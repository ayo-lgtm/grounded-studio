import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock
import wave

path = Path(__file__).resolve().parents[3] / "infra/aws/creative/director.py"
spec = importlib.util.spec_from_file_location("director", path)
director = importlib.util.module_from_spec(spec)
spec.loader.exec_module(director)


class DirectorTests(unittest.TestCase):
    def test_narration_and_caption_marks(self):
        polly = Mock()
        marks = b"\n".join(json.dumps(dict(time=i*100, value=str(i))).encode() for i in range(7))
        polly.synthesize_speech.side_effect = [
            {"AudioStream": io.BytesIO(bytes(32000))}, {"AudioStream": io.BytesIO(marks)}]
        audio, captions = director.speak(polly, "Hello", "Joanna")
        with wave.open(io.BytesIO(audio)) as stream:
            self.assertEqual(stream.getframerate(), 16000)
            self.assertEqual(stream.getnframes(), 16000)
        self.assertIn(b"00:00:00,600 --> 00:00:01,000", captions)
        self.assertIn(b"0 1 2 3 4 5", captions)

    def test_invalid_narration_not_sent(self):
        polly = Mock()
        for text, voice in [("Hello", "unknown"), ("x"*1501, "Matthew")]:
            with self.assertRaises(ValueError):
                director.speak(polly, text, voice)
        polly.synthesize_speech.assert_not_called()

    def test_signed_session_scoped_to_one_edit(self):
        s3 = Mock()
        s3.get_object.return_value = {"Body": io.BytesIO(b"/*SESSION*/null")}
        s3.generate_presigned_url.side_effect = lambda method, Params, ExpiresIn: Params["Key"]
        key = director.issue(s3)
        data = json.loads(s3.put_object.call_args.kwargs["Body"])
        self.assertEqual(key, "sessions/" + data["job"] + ".html")
        self.assertEqual(len(data["files"]), 12)
        for call in s3.generate_presigned_url.call_args_list:
            self.assertIn(data["job"], call.kwargs["Params"]["Key"])
            self.assertEqual(call.kwargs["ExpiresIn"], 1800)
            if call.args[0] == "put_object":
                self.assertEqual(call.kwargs["Params"]["IfNoneMatch"], "*")
