# Handoff, 2027-01-01

This page replaces older status claims in this folder. Details and evidence are in [the acceptance matrix](../quality/ACCEPTANCE_MATRIX.md).

## Open it

```powershell
.venv\Scripts\python.exe studio.py
```

On a new computer, run `python studio.py --setup` first. It needs Python 3.12 and ffmpeg. The studio opens at http://127.0.0.1:8710 and runs only on this computer.

## Where it stands

| Label | State |
|---|---|
| Local studio verified | Yes, on Windows 11. Makes finished videos at $0. |
| Ready to connect | Yes, by test. Eight connection types pass against stand-ins, not real services. |
| Live generation verified | No. No key and no approved budget. |
| Publishing verified | No. Publishing is switched off and only simulated. |
| Production ready | Not claimed. |

## What you can use

- Make an ad from a brief: three openings, an editor, and a checked export in 9:16, 1:1, 4:5 and 16:9 with captions, a cover and a rights file.
- Save brands with checked facts, plan campaigns, approve exact posts, and make upload kits by hand.
- Connect video services under Providers. Keys are locked on this computer and never shown again.
- Turn a spreadsheet and memo into a private narrated briefing, separate from the ad studio.
- Back up, restore, and write a totals file.

Guides: [Make my first ad](../docs/guides/make-my-first-ad.md), [Connect a provider](../docs/guides/connect-a-provider.md), [Make a private briefing](../docs/guides/private-briefing.md).

## Connections

Runway, fal, Amazon Bedrock, OpenAI, OpenRouter, any service that copies OpenAI's text format, a service you describe yourself, and a practice one. All were tested offline only.

## Skills and outside resources

27 versioned skills are in [skills/creative](../skills/creative/README.md). What was chosen or rejected from outside, with licences, is in [the resource register](../architecture/integrations/CREATIVE_RESOURCE_REGISTER.md).

## Creative review

Videos were checked as still frames, by loudness (-14 LUFS for the ads) and by file checks. The owner watched them on 2027-01-01 and judged them okay, not good: the voice does not sound real, the hooks and scripts could be stronger, and the character motion needs to be better. A second Popmiles ad, about a chair and a bag of rice, was rejected the same day because it did not say what the app does. The studio now asks for one main message and warns when an ad hides it. The next Popmiles ad, "Made for you", is being made. The Popmiles and CaughtFirst screens are concept screens and say so. Those videos use the voices built into Windows, which sound plain. New ads use Kokoro's af_heart voice, which the owner picked.

## Costs and limits

Every video except "Made for you" cost $0 in services. Its four person clips came from one approved GPU run on AWS on 2027-01-02, about 23 minutes long. This page does not have the billed cost yet. Paid work starts at a limit of zero. The owner set a $10 monthly limit for AWS, which does not cover video services.

## If something goes wrong

- A render that stops carries on from the last finished shot. Reloading the page is safe.
- `studio.py --backup FILE.zip` saves everything except provider keys. `--restore FILE.zip --data FOLDER` opens it in a new folder.
- To go back to an earlier version of the code, check out the earlier commit, and keep a backup of `data/studio` first. Rolling back was not rehearsed.

## Not finished

- No real provider, Safari, Mac, Linux, real phone or screen reader has been tried.
- The GPU worker for Wan 2.2 has made one run. It is switched off, and each new run needs the owner's yes. Its job is in `infra/aws/creative/gpu_worker/jobs/popmiles-made-for-you.json`. Full quality at 720x1280 is untested.
- Editor: adding a logo on the Brands screen, footage sound and word timing have tests but were not tried by hand.
- The older CaughtFirst, Lexura and Popmiles demos still use Windows voices and older scripts. See [the voice guide](../docs/guides/natural-voices.md).
- Wan 2.2, which makes real character motion from a picture, is in the fal connection. It has only been tested against a stand-in.
- Three skills (research log, posting calendar, script matching) have no screen.
- Instagram and Facebook sign-in is not stored, because publishing is off.
- FounderLoop does not read the totals file yet.
- The private product's full test needs Postgres and Redis, so it runs on GitHub and not on this computer.
- `grounded/creative/budget.py` is an older budget tool that the new spending control should replace.
- Popmiles still lives at heftai.app, its old name.

## Owner decisions

1. Choose a video service and a monthly limit, then add the key under Providers.
2. Decide whether to merge this branch.
3. Judge the next Popmiles ad when it is ready.
