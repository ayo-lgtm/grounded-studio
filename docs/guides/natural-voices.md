# Natural voices (Kokoro)

Kokoro is a free voice that runs on this computer. Scripts are never sent anywhere. When its files are in place the studio
offers its voices first. Without them it uses the Windows voices.

## What goes in `data/models/kokoro-dd4401a`

This folder is never committed. Get each file yourself, or ask for it to be fetched. The studio downloads nothing.

| File | From | Check |
|---|---|---|
| `model_fp16.onnx` (163 MB) | [onnx-community/Kokoro-82M-v1.0-ONNX-timestamped](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX-timestamped/tree/dd4401a9add81ac692d20e240d22ec9dda82cc29), folder `onnx` | sha256 `220724d5c5e0cc01be30f38faa6cf0c895a7cde6e7773e91db2973c8c7e5123c` |
| `tokenizer.json` | the same page | sha256 `77a02c8e164413299b4b4c403b14f8e0e1c1b727db4d46a09d6327b861060a34` |
| `voices/af_heart.bin`, `voices/am_michael.bin`, `voices/bf_emma.bin` | the same page, folder `voices` | 522,240 bytes each |

The word lists that say how words sound go in `data/models/misaki-fba1236`:

| File | From | Check |
|---|---|---|
| `us_gold.json`, `us_silver.json`, `gb_gold.json`, `gb_silver.json` (12.6 MB) | [hexgrad/misaki](https://github.com/hexgrad/misaki/tree/fba1236595f2d2bf21d414ba6e57d25256afada3/misaki/data) | `git hash-object --no-filters` gives `8ef4bdc4`, `121ba0c4`, `8c7de92c`, `9c9d2439` |

The model, voices and word lists are all Apache-2.0. Then run this once:

```powershell
.venv\Scripts\python.exe scripts\prepare_kokoro.py
```

It needs the `onnx` package, and narration needs `onnxruntime`.

## Good to know

- Speaking takes longer than the recording itself: about 45 seconds for 28 seconds of speech on the studio laptop (i5-1240P).
  Each line is kept, so it is only made once.
- Word times come from the model, so captions follow the voice.
- If it meets a name it cannot say, it stops and tells you. Add the name to the pronunciation list, spelled the way it sounds.
- The compact model file gave broken sound on some lines here. The step above fixes that.
- Nobody has checked Nigerian English with it. It offers American and British voices only.
