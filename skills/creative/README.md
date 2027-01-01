# Creative skills

Twenty-seven skills that Creative Studio can run. Each takes a project, a clip or some text and returns a result plus suggested edits. Nothing is saved, published or paid for until you accept it.

The playbooks in the folder above are different: they are written rules for Private Briefings. Private material is refused here before a skill starts.

## Try one

From the project folder, with the studio installed:

    PYTHONPATH=apps/engine:. python -m skills.creative list
    PYTHONPATH=apps/engine:. python -m skills.creative sample edit-request
    PYTHONPATH=apps/engine:. python -m skills.creative check

On Windows, run `$env:PYTHONPATH="apps/engine;."` in PowerShell first, then the part that starts with `python`.

## What is here

| Collection | Skill | What it does |
|---|---|---|
| Strategy and research | `audience-brief` | Turns a project into a one-page brief: who it is for, what hurts, what is proven, and four angles to try. |
| Strategy and research | `research-log` | Keeps dated trends, competitor notes and numbers with their links, and marks which are old or only a guess. |
| Writing and direction | `edit-request` | Turns a request like “make the opening faster, keep the voice and replace scene three” into exact edits you can accept. |
| Writing and direction | `localization-pack` | Gives a translator each line with its time limit, then checks the translation before it goes in. |
| Writing and direction | `opening-lines` | Writes more openings, each built on a different argument and a checked fact. |
| Writing and direction | `script-tighten` | Removes padding words and shows how long each line takes to say, before and after. |
| Instagram and distribution | `carousel-kit` | Draws a cover and swipeable slides from the script, in the brand's own type and colours. |
| Instagram and distribution | `platform-copy` | Writes the post text, tags, alt text and tracked link for each platform, inside its published limits. |
| Instagram and distribution | `posting-calendar` | Spreads approved pieces over the days and times you choose, in your own time zone. |
| Instagram and distribution | `publishing-check` | Compares a finished export with a channel's published rules and lists what you still have to do by hand. |
| Instagram and distribution | `reel-structure` | Checks the opening, the cuts and the ending against how long people actually wait. |
| Animation and cinematography | `shot-direction` | Writes a card for every scene: what moves, the key poses and when they land, the camera, the cut and what must stay the same. |
| Animation and cinematography | `tap-zooms` | Turns the taps you mark on a screen recording into smooth zooms that hold long enough to read. |
| Editing and postproduction | `cut-rhythm` | Sets cuts and wipes so the big turns get a wipe and everything else cuts clean. |
| Editing and postproduction | `footage-repair` | Makes a new copy of a clip with the shake reduced, the brightness evened out and the background hiss lowered. |
| Editing and postproduction | `footage-scout` | Watches a clip and picks where to start it, avoiding black, frozen and shaky-cut moments. |
| Editing and postproduction | `reframe-focus` | Finds where the movement is in a clip and centres the crop there for tall, square or wide versions. |
| Speech and audio | `align-script` | Lines up your written script with what was heard in a recording, so captions use your spelling and the real times. |
| Speech and audio | `caption-check` | Checks captions for speed, length, overlap and platform buttons, and writes subtitle files with readable line breaks. |
| Speech and audio | `narration-prep` | Finds words a voice is likely to say wrong, and lines that are too fast to follow. |
| Speech and audio | `sound-cues` | Lists every sound and when it lands, and suggests a music mood and level that leave room for the voice. |
| Product and business content | `data-brief` | Turns a spreadsheet saved as CSV into cited figures, slides and narration, and checks sentences against the data. |
| Product and business content | `recording-chapters` | Splits a screen recording where the screen changes, with a start time and a still for each part. |
| Quality and growth | `claim-check` | Reads every line and flags promises, numbers and endorsements that need proof before you run the ad. |
| Quality and growth | `experiment-plan` | Builds versions of an ad that differ in exactly one thing, and says how many views a fair answer needs. |
| Quality and growth | `performance-review` | Reads exported results, keeps missing numbers apart from zeros, and suggests the next test. |
| Quality and growth | `rights-check` | Lists everything in the video that belongs to someone, and what you must settle before paying to promote it. |

## Calling a skill from the studio

```python
from skills.creative import Library, LocalContext
from skills.creative.library import apply

lib = Library(store.root / "skills.json")          # remembers on/off and version choices
ctx = LocalContext(store)                          # refuses private footage
shots = pipeline.preflight(store, doc, "draft")["shots"]

r = lib.run("caption-check", {"doc": doc, "timeline": shots}, ctx)
r["output"]; r["changes"]; r["provenance"]         # keep provenance in the project manifest

new = apply(doc, r["changes"])                     # {"doc", "applied", "skipped"}; locked shots are skipped
store.save(pid, new["doc"], base, "Caption check")
```

`web.py` has ready-made routes for search, preview, on/off, version choice, run and apply.

## Rules every skill follows

- **A contract.** `skill.json` says what it does, when it fails, its limits and what it may touch. Input and output are checked on every run.
- **Permission.** Reading footage, running FFmpeg and writing files are refused unless the contract asks for them. There is no permission for network, publishing or spending, because no skill may do them.
- **Releases do not change.** `library.lock.json` holds a fingerprint of every released version. An edited one will not run.
- **Rollback.** Old versions stay in their folders. `lib.use_version("caption-check", "1.0.0")` goes back; `None` follows the newest.

The code check stops mistakes. It is not a sandbox, so never drop in a skill written by someone else without reading it.

## Adding or changing one

Copy the newest version folder to a new number, edit it, save its real output in `sample.json`, add a test, then run `python -m skills.creative release`. It refuses to change a version that is already released.

## Not covered

- Turning speech into text. The private side has a local transcriber, but Creative Studio does not install one yet. `align-script` is ready for its word times.
- Recording the voice. The studio's own narration does that; `narration-prep` and `caption-check` work around it.
- Opening web links, reading text off a screen and detecting faces.
- Translation. `localization-pack` checks a translation but does not write one.
- Platform limits were read on 2027-01-01 and warn after 90 days. LinkedIn's page did not state a length limit, so none is checked.
