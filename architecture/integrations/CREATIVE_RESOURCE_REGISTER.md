# Creative resource register

What the skills library uses, what it turned down, and how to take each thing out. Checked 2027-01-01.

Licences and versions came from package registries, GitHub search records and the vendors' own pages. Commit ids came from a read-only query of each public repository, and one licence file header (OpenMontage) was read there. No candidate's code was cloned, installed or run, and no model was downloaded. FFmpeg, skia-python and NumPy were already part of the studio.

The data is in `creative_resource_register.json`. This page is made from it.

## Selected

| Resource | Version or commit | Licence | Why | Tested | How to remove |
|---|---|---|---|---|---|
| [FFmpeg](https://ffmpeg.org) | Version the person installs; tested with 6.1.1 | LGPL-2.1+ or GPL-2+, depending on the build. vidstab and x264 exist only in GPL builds. Shipping such a build with the product would carry GPL duties. | Cutting, measuring, steadying and encoding in one mature program. Run as a separate program, never linked or shipped. | Ran here: scene, freeze and black detection, vidstab, colour, encoding. | Required by the studio. To stop skills using it, turn off footage-scout, reframe-focus, footage-repair and recording-chapters. |
| [skia-python](https://pypi.org/project/skia-python/) | 144.1, sha256 523bcef269009065e357b7d632b6cfe81d6d5ac3bc57ccceca9e860b699dc3ce (first file listed) | BSD | Already draws the studio's frames, so slides match the video. | Ran here: six carousel slides drawn and looked at. | Turn off carousel-kit. |
| [NumPy](https://pypi.org/project/numpy/) | The studio's own range, >=1.26,<3 | BSD-3-Clause | Already a studio dependency. Measures movement. | Ran here. | Turn off the three skills. |
| [faster-whisper](https://pypi.org/project/faster-whisper/) | 1.1.1 in the private worker. 1.2.1 is newest, sha256 79a66ad50688c0b794dd501dc340a736992a6342f7f95e5811be60b5224a26a7 | MIT. Creative Studio does not install it yet. Model files are a separate download that needs approval. | Already the private transcriber. Runs on a processor without a graphics card. align-script accepts its word times. | Package not run here. align-script was tested with made-up word times. | Nothing new was added. Remove the worker's line to drop it. |

## Kept for later

| Resource | Version or commit | Licence | Why | Tested | How to remove |
|---|---|---|---|---|---|
| [Blender](https://pypi.org/project/bpy/) | 5.3.1, sha256 d25e7d51d617d671bd759c62e28df5457beef92b0d250ed2d18aa900906983dd | GPL. Run only as a separate program. Linking bpy into the app would bring GPL duties. | The repository already has a Blender adapter for trusted scene files. The studio's own rig covers today's movements without a large install. | Not installed or run. | Delete apps/engine/grounded/creative_blender.py. |
| [Manim](https://pypi.org/project/manim/) | 0.22.1, sha256 797ee45a3c722a9da428bda9f11cd996ba951af5303b609dfb790352c56a46ea | MIT | Good for maths and charts. Needs extra system packages. data-brief already returns what the studio needs to draw a chart. | Not installed or run. | Nothing to remove; it was never added. |
| [HyperFrames](https://registry.npmjs.org/hyperframes/latest) | 0.10.86 | Apache-2.0 | The best open option if web-page animation is ever needed. Needs Node 22.19 or newer and drives a browser, and it changes almost daily. | Not installed or run. | Nothing to remove; it was never added. |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | 619d70d542ce68fc35270e9285c230dd27ef384b (newest on 2027-01-01; not reviewed) | GPL-3.0. Keep it on its own server. Each model and add-on has its own licence. | Workflows already exist under infra/aws/creative. It needs a graphics card, which needs quota and a budget. | Not installed or run. | Delete infra/aws/creative/workflows and the worker that reads them. |
| [Wan 2.2](https://github.com/Wan-Video/Wan2.2) | 1ea34ff48f87168174e12956e200b1d908b1c5ff (newest on 2027-01-01; not reviewed) | Apache-2.0 for the code. Model files are separate. Pin and read their licence before any download. | The leading open choice for generated movement, blocked by the same quota and budget. | Not installed or run. | Delete the wan22 workflow files. |
| [Earshot](https://github.com/Leonxlnx/earshot) | 613c86743cc912c1dbbbf7a8c54ac472184b5b05 (newest on 2027-01-01; not reviewed) | MIT | Makes sound effects from code. Worth a listen if the studio's own two effects feel thin. | Not installed or run. | Nothing to remove; it was never added. |
| [Kokoro voices](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX-timestamped/tree/dd4401a9add81ac692d20e240d22ec9dda82cc29) | dd4401a, model sha256 220724d5c5e0cc01be30f38faa6cf0c895a7cde6e7773e91db2973c8c7e5123c | Apache-2.0 model, voices and word lists. We do not use kokoro-onnx, because it installs espeak-ng and phonemizer, which are GPL-3.0. | The clearest rights of any local voice for a paid ad. | Model and three voices downloaded with the owner's approval and run on 2027-01-01. Four word lists from hexgrad/misaki (fba1236, Apache-2.0) downloaded the same day with the owner's approval. | Move its folder out of data/models. |
| [Piper voices](https://pypi.org/project/piper-tts/) | 1.9.3, sha256 6d513cd25408d510900cecc6341c7ee9ce0d8fac6df25714ba265267b5d546c8 | GPL-3.0-or-later. The package page does not state voice licences. Check each voice. | The private side already runs an older Piper as a separate program. | Not installed or run. | Remove it from infra/install-local-models.sh. |

## Rejected

| Resource | Version or commit | Licence | Why | Tested | How to remove |
|---|---|---|---|---|---|
| [OpenAI Whisper](https://pypi.org/project/openai-whisper/) | 20250625, sha256 37a91a3921809d9f44748ffc73c0a55c9f366c85a3ef5c2ae0cc09540432eb96 | MIT | faster-whisper already does this job in the repository. | Not installed or run. | Nothing to remove; it was never added. |
| [Three.js](https://www.npmjs.com/package/three) | 0.188.0 | MIT | Needs a browser to render frames. No skill needs real 3D yet. | Not installed or run. | Nothing to remove; it was never added. |
| [Motion Canvas](https://www.npmjs.com/package/@motion-canvas/core) | 3.17.2 | MIT | A second animation system in another language, for results the studio already draws. | Not installed or run. | Nothing to remove; it was never added. |
| [Remotion](https://www.remotion.dev/docs/license/pricing) | 4.0.553 | Remotion's own licence; not open source. Prices as shown on 2027-01-01. | Free only up to 3 people. Automated rendering for larger companies costs 0.01 US dollars a render with a 100 dollar monthly minimum, and the next version requires usage reporting. | Not installed or run. | Nothing to remove; it was never added. |
| [MotionClone](https://github.com/LPengYang/MotionClone) | 8b3d937f005a90c2950c2ec96332fa5c34190c70 (newest on 2027-01-01; not reviewed) | None stated | With no licence there is no right to use it. Last changed in June 2025. | Not installed or run. | Nothing to remove; it was never added. |
| [OpenMontage](https://github.com/calesthio/OpenMontage) | 08e2151fa02de28a5d6a312b3d575692bf147ad7 (Internet-Well's pin) | AGPL-3.0-only | Using changed code in a hosted product can require publishing our own source. Its published idea of stages with approval gates is common practice. No code or prompt text was copied. | Not installed or run. | Nothing to remove; it was never added. |
| [FFmpeg skill (kajisho5)](https://github.com/kajisho5/ffmpeg-skill) | 79cd9ec0ccdd9c1e87a0280990f2790ac6f7041a (newest on 2027-01-01; not reviewed) | Unclear: GitHub does not recognise it | Internet-Well lists MIT, but GitHub's record does not confirm it. Our skills were written without it. | Not installed or run. | Nothing to remove; it was never added. |
| [Claude Shorts and Motion Skills](https://github.com/AgriciDaniel/claude-shorts) | a369fad9d84287edbb8fa3ab515f268e770f683b and eaa73411fc299ef205c89ada88f0d74f018378d1 (newest on 2027-01-01; not reviewed) | MIT | Instructions for a chat assistant, not callable code. reel-structure, cut-rhythm and shot-direction do the job with tests. | Not installed or run. | Nothing to remove; it was never added. |
| [PySceneDetect](https://pypi.org/project/scenedetect/) | 0.7.4, sha256 c3e8dc4ec2d5e85f3431469cc3a2f389ae24f098c19bd3e345336a8c1b56f6ad | BSD-3-Clause | FFmpeg already finds the cuts, so this would be one more thing to install. | Not installed or run. | Nothing to remove; it was never added. |

## Corrections to the older register

`INTERNET_WELL_REGISTER.md` is from 2026-12-25 and stays as the record of that audit. Three entries read differently now:

- **FFmpeg skill** is listed there as MIT and already integrated. GitHub does not recognise its licence, and nothing in the skills library uses it.
- **MotionClone** still has no licence.
- **Claude Shorts and Motion Skills** are listed there as adapted. The new skills do not draw on them.
