"""Kokoro: words to sounds with a tiny word list, and word times from a stand-in model. No model file is needed."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from grounded.production import kokoro, voice

WORDS = {"pop": "pˈɑp", "mile": "mˈIl", "rice": "ɹˈIs", "cook": "kˈʊk", "plan": "plˈæn", "idea": "Idˈiə", "the": "ðə",
         "to": "tə", "a": "ɐ", "you": "ju", "fifteen": "fˌɪftˈin", "minute": "mˈɪnət", "A": "ˈA", "W": "dˈʌbəlju",
         "S": "ˈɛs", "read": {"DEFAULT": "ɹˈid", "VBD": "ɹˈɛd"}, "want": "wˈɑnt",
         "have": {"DEFAULT": "hæv", "None": "hˈæv"}}


class Sounds(unittest.TestCase):
    def say(self, text):
        return " ".join(s for s, _ in kokoro.sounds(WORDS, text))

    def test_words_endings_and_names(self):
        self.assertEqual(self.say("read"), "ɹˈid")
        self.assertEqual(self.say("ideas, minutes"), "Idˈiəz , mˈɪnəts")
        self.assertEqual(self.say("cooked planned wanted"), "kˈʊkt plˈænd wˈɑntᵻd")
        self.assertEqual(self.say("planning"), "plˈænɪŋ")
        for name in ("Popmiles", "PopMiles"):
            self.assertEqual(self.say(name), "pˈɑpmˌIlz")
        self.assertEqual(self.say("AWS"), "ˌAdˌʌbəljuˈɛs")
        self.assertEqual(self.say("the rice the idea"), "ðə ɹˈIs ði Idˈiə")
        self.assertEqual(self.say("you want to."), "ju wˈɑnt tˈu .")
        self.assertEqual(self.say("A plan you have. You have a plan"), "ɐ plˈæn ju hˈæv . ju hæv ɐ plˈæn")

    def test_an_unknown_word_says_what_to_do(self):
        with self.assertRaisesRegex(kokoro.CannotSay, "pronunciation list"):
            self.say("Zyxw")

    def test_numbers(self):
        for text, words in {"15": "fifteen", "0": "zero", "100": "one hundred", "1,250": "one thousand two hundred fifty",
                            "2027": "twenty twenty seven", "1905": "nineteen oh five", "2005": "two thousand five",
                            "$4.50": "four dollars fifty cents", "$1": "one dollar", "20%": "twenty percent",
                            "3.14": "three point one four", "2000000": "two million"}.items():
            self.assertEqual(" ".join(kokoro.number_words(text)), words, text)

    def test_long_lines_are_split_and_keep_every_word(self):
        parts = kokoro.sounds(WORDS, "You cook the rice. " * 60)
        chunks = kokoro._chunks(parts)
        self.assertGreater(len(chunks), 1)
        self.assertEqual([p for c in chunks for p in c], parts)
        self.assertTrue(all(sum(len(s) + 1 for s, _ in c) <= 430 for c in chunks))


class FakeModel:
    """Every sound lasts two steps, and the voice is a plain tone."""

    broken = False

    def run(self, _, given):
        n = given["input_ids"].shape[1]
        made = 0.4 * np.sin(np.arange(n * 2 * kokoro.FRAME) * 0.05).astype(np.float32)
        if self.broken:
            made[5] = np.nan
        return made[None], np.full((1, n), 2, dtype=np.float32)


class Speaking(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.at = Path(tmp.name) / "model"
        (self.at / "voices").mkdir(parents=True)
        (self.at / kokoro.MODEL).write_bytes(b"x")
        chars = sorted({c for v in WORDS.values() for c in (v if isinstance(v, str) else "".join(v.values()))} | set(" .,?ðizs"))
        (self.at / "tokenizer.json").write_text(json.dumps({"model": {"vocab": {c: i + 1 for i, c in enumerate(chars)}}}))
        np.zeros((510, 256), dtype=np.float32).tofile(self.at / "voices" / "af_heart.bin")
        for patch in (mock.patch.dict(os.environ, {"KOKORO_DIR": str(self.at)}),
                      mock.patch.object(kokoro, "_runtime", lambda: True),
                      mock.patch.object(kokoro, "_session", lambda p: self.model)):
            patch.start()
            self.addCleanup(patch.stop)
        self.model = FakeModel()
        kokoro._lexicon.cache_clear()
        self.addCleanup(kokoro._lexicon.cache_clear)
        self.cache = Path(tmp.name) / "cache"

    def lists(self):
        (self.at / "us_gold.json").write_text(json.dumps(WORDS), encoding="utf-8")

    def test_not_offered_until_everything_is_there(self):
        self.assertEqual(kokoro.voices(), [])
        self.lists()
        self.assertEqual([v["id"] for v in kokoro.voices()], ["kokoro:af_heart"])
        self.assertEqual(voice.resolve("auto")["id"], "kokoro:af_heart")

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_word_times_come_from_the_model(self):
        self.lists()
        take = voice.speak(["You cook the rice."], "kokoro:af_heart", 0, {}, self.cache)[0]
        self.assertEqual(take["timing"], "exact")
        self.assertEqual([w["word"] for w in take["words"]], ["You", "cook", "the", "rice."])
        starts = [w["start"] for w in take["words"]]
        # one silent step, then "ju " is three sounds of two 25 ms steps each
        self.assertAlmostEqual(starts[1] - starts[0], 0.15, delta=0.06)
        self.assertEqual(starts, sorted(starts))
        self.assertTrue(voice.speak(["You cook the rice."], "kokoro:af_heart", 0, {}, self.cache)[0]["reused"])

    def test_bad_sound_and_unknown_words_stop_with_a_reason(self):
        self.lists()
        with self.assertRaisesRegex(voice.VoiceUnavailable, "Zyxw"):
            voice.speak(["Zyxw"], "kokoro:af_heart", 0, {}, self.cache)
        self.model.broken = True
        with self.assertRaisesRegex(voice.VoiceUnavailable, "broken sound"):
            voice.speak(["You cook."], "kokoro:af_heart", 0, {}, self.cache)

    def test_running_out_of_memory_says_so(self):
        self.lists()
        with mock.patch.object(self.model, "run", side_effect=RuntimeError("Failed to allocate memory for requested buffer")):
            with self.assertRaisesRegex(voice.VoiceUnavailable, "out of memory"):
                voice.speak(["You cook."], "kokoro:af_heart", 0, {}, self.cache)


if __name__ == "__main__":
    unittest.main()
