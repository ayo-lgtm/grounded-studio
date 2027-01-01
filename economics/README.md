# Costs and spending limits

`spend/estimate.py` prices a project before anything is sent. `spend/guard.py` holds the money and refuses work that would pass a limit. Both use only the Python standard library. Neither is connected to the app yet.

Money is a whole number of millionths of a dollar. `dollars()` turns it into text.

```python
from economics.spend.estimate import cloud_render, cloud_voice, line, quote
from economics.spend.guard import SpendGuard

q = quote(cloud_render(25, scene="s1", max_attempts=2), provider="aws", model="ohio")
# Show q["known_expected"], q["maximum"], q["by_scene"] and q["unknown"].
# The person approves that exact quote.

job = guard.reserve(key, workspace=w, project=p, quote=q, approved=q["fingerprint"])
if job["created"]:
    guard.start(key)            # just before the request
    guard.sent(key, vendor_id)  # as soon as the provider answers
    guard.settle(key, actual)   # the real charge, for failures too
```

Rules the caller must follow:

- Save the approved fingerprint when the person approves. Do not fill it in from the new quote.
- Give each try its own `key` and pass `retry_of`. If a quote's `max_attempts` is above 1, all those tries must happen inside the one reservation.
- After a timeout call `lost_track`. Do not send again until the provider says what happened.
- Run `sweep()` at startup and every few minutes, and look up what it returns under `ask_provider`.
- Turn off automatic retries in the provider's client library.
- Call `set_limits` and `resume` only from a screen the owner uses.
- Keep one spending record for the whole app. It is a local file, so a hosted studio with several servers needs a shared database version first.

To price a revision, pass `only_scenes={"s3"}`. To add a price, read it from the vendor's own list and record the date in `prices.json`. Prices older than 90 days are treated as unknown.

The cap covers what the app sends. It cannot see charges made outside the app, and a provider can still charge more than it quoted. If that happens the full charge is recorded and all paid work stops.

Tests: `python -m unittest discover -s economics/tests -t .`
