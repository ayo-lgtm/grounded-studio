# Acceptance matrix

The one living list of what the Creative Studio must do and how we know. Last updated 2027-01-01.

Status words: **verified** (ran and checked, evidence named), **partial** (some of it works), **blocked** (waiting on something outside the code), **missing** (not built).
Nothing here means a person approved the video. Watching at normal speed with sound is still Ayo's call.

| ID | What you see | When it fails | Code | Test or evidence | Status |
|---|---|---|---|---|---|
| A1 | `python studio.py` opens the studio; `--check` names anything missing | Prints what to install and how | `studio.py` | `--check` run on Windows 11, 2027-01-01 | verified on Windows; Mac and Linux not tried |
| A2 | Create an ad from a brief, brand, audience, channel, length and budget | Says which answer is missing | `web/studio/app.js`, `studio_api.py` | Browser run 2027-01-01; `test_studio_api` | verified |
| A3 | Three openings that make different arguments | A brand without facts asks for one, never invents | `production/planner.py`, `brands.py` | `test_three_openings_differ_in_argument_and_picture` | verified |
| A4 | Narration recorded on this computer, captions follow each word | Warns and uses estimated times | `production/voice.py` | Word times checked against pauses, within about 0.1 s | verified on Windows voices only |
| A5 | Play, scrub, pick a shot, edit, undo, redo, autosave | An older window is refused, nothing is lost | `app.js`, `production/store.py` | Browser run 2027-01-01: undo, redo, two-window conflict and keeping a copy; `test_conflicting_save_is_refused_and_restore_works` | verified |
| A6 | Changing one line or shot redraws only that shot | Status line says how many changed | `production/pipeline.py` | `test_edit_rerenders_only_the_changed_shot`, REQ-1 | verified |
| A7 | Full-quality vertical MP4 with sound, plus captions, cover, copy, manifest, rights | Failed checks block the export and say why | `pipeline.py`, `verify.py` | In-app export 2027-01-01, all file checks pass | verified |
| A8 | Square, portrait and wide versions | As above | `pipeline.py`, `scenes.py` | `test_every_shape_passes_inspection` (end card only) | partial: other scenes not reviewed in these shapes |
| A9 | Interrupted render resumes; cancel leaves nothing behind | Stops after repeated failures | `pipeline.py` | `test_interrupted_job_resumes...`, `test_cancel_leaves_no_partial_files` | verified |
| A10 | Upload footage in pieces, resume, state your rights | Refuses files that are not video | `store.py`, `studio_api.py` | `test_upload_resumes_and_refuses_fake_video` | verified by test; not tried in the browser |
| A11 | Private briefing footage never enters this studio, even as an unused reference | Refused on save, preview and render | `store.check_boundary` | `test_private_asset_cannot_be_used`, REQ-1 | verified |
| A12 | Other websites cannot drive the studio | 403 | `studio_api.local_only` | `test_other_sites_and_hosts_are_refused` | verified |
| A13 | Works on a phone-sized screen | | `app.css` | 320, 390, 768, 1366 and 1920 px emulated, no sideways scroll | partial: real phones and Safari not tried |
| B1 | Layers (text, arrow, box, logo, blur) that move, fades, footage sound, caption word timing, safe area guide | Old caption timing is dropped with a warning when the line changes; private areas are blurred from the first frame | `production/layers.py`, `document.py`, `app.js` | `test_layers_*`, `test_layer_rules`, `test_hand_timed_captions_*`, `test_footage_sound_*`; text layer added and dragged in the browser | partial: moves, blur, sound and word timing not yet tried by hand in the browser; no free-form masks or ripple trim |
| B2 | Settings, Providers: connect a service, see five separate checks, set its budget and the limits for everything, stop all paid work; Make a clip shows the price and exactly what leaves before you approve | Says why: key refused, no budget, price unknown, stopped. Nothing is sent | `web/studio/app.providers.js`, `providers_api.py`, `services/byok_gateway` | 49 gateway tests, `test_providers_api` (6), browser run 2027-01-01 with the practice provider from connection to footage | partial: screens verified with practice clips; no real provider tried; guided mapping for an unlisted provider missing; text, speech and image providers can be connected but nothing uses them yet |
| B3 | Campaigns, platform presets, calendar, tracked links, upload kits, results import | | | | missing |
| B4 | Helpers tab: 27 versioned skills, 24 can be opened in the editor. Each suggestion is accepted by hand and recorded in the project | Says what is missing; nothing changes until accepted; undo brings it back | `web/studio/app.skills.js`, `skills/creative`, `skills_api` | Skill tests (43), `test_helper_suggestions_are_recorded...`; browser run 2027-01-01: 23 gave results, the ready-to-publish check asked for an export first; accept, undo and clip repair tried | partial: research log, posting calendar and script matching need screens that hold their data |
| B5 | Six demo projects | | | Popmiles only | partial |
| B6 | AWS Ohio deployment and GPU use | The GPU template cannot launch one until enabled | `infra/aws/creative` | Quota read from AWS 2027-01-01: 4 on-demand G/VT vCPUs, Spot 0, no GPU instances; `infra/aws/creative/tests` | blocked: GPU worker not built, no approved GPU budget |
| B8 | Nothing paid runs without an approved price and room under every limit | Refuses unknown or changed prices; holds money when a provider goes quiet; stops if overcharged | `economics/spend` | 19 tests; 24 requests at once under a $5 cap let one $5 job through, 5 rounds | partial: not connected to the app yet; `creative/budget.py` still used by the older Director's Room |
| B7 | Live paid video generation | | | No key, no approved budget. AWS workstream reports Nova Reel is not offered to this account in three US regions and Luma Ray 2 only in us-west-2 | blocked |
