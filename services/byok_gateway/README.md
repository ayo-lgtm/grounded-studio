# Provider Center, server side

This service keeps provider keys encrypted, prices a shot, sends it once, follows it to the end and
downloads the result. It runs on this computer and is separate from Private Briefings.

Start it from the project root:

    PYTHONPATH=services:. python -m byok_gateway

It answers on http://127.0.0.1:8791. Test it with:

    PYTHONPATH=apps/engine:services:. python -m unittest discover -s services/byok_gateway/tests -p "test_*.py"

## What can be connected

| Provider | Use | Needs | Price comes from |
| --- | --- | --- | --- |
| `runway` | Video from words or a still | Key | Table in `adapters/runway.py`, read 2027-01-01 |
| `fal` | Video from words (Kling 3.0), video from a picture (Wan 2.2) | Key | Kling read live from fal. Wan from its page, or fal's live price if higher |
| `aws-bedrock` | Video (Luma Ray2, Oregon only) | AWS role, private bucket, accepted model terms | Entered by the owner with the date |
| `openrouter` | Planning and scripts | Key | Read live from OpenRouter |
| `openai`, `openai-compatible` | Planning and scripts | Key, or a server on this computer | Entered by the owner with the date |
| `simulator` | Practice | Nothing | Free. Every result is marked simulated |

Images, vision, transcription, speech, sound and enhancement have slots but no adapter yet. Google's Veo on the
Gemini API and Amazon Nova Reel were left out because both have been shut down.

**Nothing here has been run against a live provider.** Tests use offline stand-ins built from the published pages.
The fal and OpenRouter pages were stored copies from November 2026. OpenAI's own pages were not read.

## Order of calls

Send `X-Tenant-Id` (it defaults to `founder`). Errors look like
`{"problem": {"code", "message", "retryable", "retry_after"}}`, and `message` can be shown as it is.

1. `GET /v1/catalog` lists providers, models, choices, slots and the setup fields to show.
2. `POST /v1/connections` with `{provider, name, api_key, config}`. The key is never returned, only a masked ending.
3. `POST /v1/connections/{id}/check` asks the provider, for free, if the key works.
   `POST /v1/connections/{id}/contract-test` tests our side offline.
4. `PUT /v1/connections/{id}/budget` with `{monthly_usd, daily_usd}`. This is the owner's approval. It starts at zero.
   `PUT /v1/limits` with `{per_job, per_project, daily, monthly, concurrent, attempts}` sets the app-wide limits, which
   also start at zero. Both must allow a job. `GET /v1/limits` shows what is used and left.
5. `PUT /v1/defaults/{slot}` with `{workspace, connection_id, model}`. A null connection clears it.
6. `POST /v1/estimates` with `{connection_id, workspace: "creative", shot}`. The answer shows the price and exactly
   what would leave. If `can_be_approved` is false, do not offer a send button.
7. `POST /v1/jobs` with the same fields plus `estimate_id`, `approved_max_usd`, `idempotency_key` and `project`.
   Use one new `idempotency_key` for each press of the button, and repeat it when you retry the web request.
8. `GET /v1/jobs/{id}` every few seconds. Then `GET /v1/jobs/{id}/video`.

`shot` is `{model, prompt, duration, ratio, resolution, audio, seed, images}`. Each image is
`{asset_id, name, workspace: "creative", rights: "own" | "licensed" | "synthetic", approved: true, role, data_b64}`.
Anything from another workspace, without rights or without approval is refused.

Other calls:

- `POST /v1/jobs/{id}/cancel`.
- `POST /v1/jobs/{id}/look-up`, for a job with `needs_lookup`.
- `PUT /v1/jobs/{id}/cost`, to enter what the bill says.
- `DELETE /v1/jobs/{id}/provider-copy`.
- `PUT /v1/connections/{id}/key` and `/enabled`, and `DELETE /v1/connections/{id}`.
- `POST /v1/stop` with `{stopped}`, the emergency stop. It stops this service and the app-wide record together.
- `POST /v1/text` for planning and scripts. It needs `nonconfidential: true`.

Statuses are separate on purpose: configured, authenticated, permissions verified, contract-tested and live generation
verified. Only a real downloaded video sets the last one.

## Money

- A real paid call needs both an approved budget here and limits in the app-wide record, `economics/spend`. If that
  record is missing, every real paid call is refused.
- The estimate is held before sending. Two calls cannot spend the same money.
- If the provider gives no clear answer, the job is marked unknown, the money stays held and it is never sent again.
- A price that is unknown or over 90 days old cannot be approved.
- There is no automatic switch to another provider and no automatic resend.

## Settings

| Variable | Meaning |
| --- | --- |
| `BYOK_DATA_DIR` | Where keys, jobs and results live. Default `~/.grounded-studio/gateway` |
| `BYOK_MASTER_KEY_B64` | The key that locks the others, from a secret manager. Without it, a `master.key` file is made |
| `BYOK_SPEND_DB` | The app-wide spending record. Default `spend.db` in the data folder |
| `BYOK_GATEWAY_TOKEN` | Required to answer anything other than this computer |
| `BYOK_PUBLIC_CALLBACK_URL` | Public address for signed callbacks. Without it, the service only asks |
| `BYOK_TEXT_HOSTS` | Extra approved hosts for compatible text services, separated by commas |
| `BYOK_PORT` | Default 8791 |
| `MUSE_MONTHLY_LIMIT_USD` | Must be set before the older Meta Muse connection can spend. It used to default to 10 |

On Windows, `master.key` is protected by the user's profile folder permissions only.

## Adding a provider

1. Add a class in `adapters/` based on `contract.Adapter`. Name the hosts it may reach, and turn every failure into
   a `Fault`. Set `ambiguous=True` whenever the provider may have accepted the job.
2. List it in `adapters/__init__.py`.
3. Teach `simulator.py` its answers, so the contract test covers it.
4. Record where the price was read and when.

`providers.py` and the older `/generate` call remain for the existing Meta Muse, HeyGen and OpenArt code.
