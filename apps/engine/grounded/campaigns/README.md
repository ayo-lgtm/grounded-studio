# Campaigns

Plans a campaign, makes its videos through the existing studio, and gets each post approved and packed for upload.
It opens no network connection. Publishing, ads and spending are off.

## For the screens

```python
svc = Campaigns(store)          # the same Store the studio API already uses
res = Results(svc)
link = Meta(svc)                # no transport: shows setup steps, refuses to send. Meta(svc, Simulator(), ...) for a demo
```

| Screen | Calls |
|---|---|
| Campaign list and brief | `svc.campaigns()`, `create(doc)`, `campaign(id)`, `update(id, doc, base)`, `archive(id)` |
| Angles, openings, cuts, covers, copy, shots | `svc.plan(id)` |
| Make a version in the editor | `svc.make_project(id, variant_id, preset_id)` returns a normal studio project |
| Platform limits | `svc.presets()`, `recheck(preset, field, value, source_url, date)` |
| Post draft | `svc.draft(id, preset_id, variant_id, **fields)`, `post(id)`, `edit(id, doc, base)`, `check(id)` |
| Calendar | `svc.calendar(start, end, timezone, campaign_id=None)` |
| Approval queue | `svc.queue()`, `ask(id)`, `review_sheet(id)`, `approve(id, fingerprint=, approver=, confirmed=[...])`, `withdraw(id, reason)` |
| Upload kit | `kits.build(svc, [post ids])` returns the zip's path; `svc.mark_posted(id, url, by)` |
| Results | `res.import_csv(id, data, name=, platform=, currency=, revenue_evidence=)`, `summary(id)`, `recommend(id)` |
| Instagram and Facebook | `link.readiness()`, `begin()`, `finish(query)`, `accounts()`, `renew(id)`, `disconnect(id)`, `prepare(post)`, `publish(post)`, `status(post)`, `ad_draft(post)`, `ad_check(post, ad_account)` |

Document shapes are in `model.py`. Errors match the studio API's `guard`: `KeyError` 404, `Conflict` 409, `ValueError` and `PermissionError` 422.

Rules the screens must keep:

- Show everything in `review_sheet()["snapshot"]` and make the approver tick every item in `["confirm"]`. Send back the `fingerprint` that was on screen.
- Show `status()["text"]` wherever a simulated result appears. It is not a real post.
- `check()["safe_zone"]` is a rectangle in fractions of the frame, to draw over the preview. It is missing where no official figure was found.
- Findings have a `level`: `block` stops approval, `warn` is for a person to judge.

## Before real publishing

1. Ayo approves switching it on.
2. A Meta Business-type app, a professional Instagram account linked to a Page, and the permissions in `meta.SCOPES`.
3. A reviewed network transport outside `apps/` (the privacy scan keeps HTTP clients out), and `LIVE_PUBLISHING` changed on purpose.
4. An encrypted token store with `put`, `get` and `drop`. The default one forgets tokens when the studio closes.
5. One approved test post to an account Ayo owns.

Meta's error-code page could not be read when this was written, so check the codes in `meta.explain` first.
Pictures and carousels cannot be sent this way, because Meta only fetches them from a public web address. Use the upload kit.

On Windows, time zones need `tzdata` installed.
