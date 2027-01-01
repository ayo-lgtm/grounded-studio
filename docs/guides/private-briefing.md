# Make a private briefing

A private briefing turns your own spreadsheet and notes into narrated slides. Every slide shows the cell or paragraph it came from. This side of the product never uses an outside AI service, and its files cannot be used in the ad studio.

## See it work with made-up data

This makes the same briefing twice. The second time, one number in the spreadsheet has changed.

```powershell
$env:PYTHONPATH = "apps/engine"; .venv\Scripts\python.exe -m grounded.briefing_demo --out data\demos\private-briefing
```

Open `walkthrough.mp4` and `deck.html` in the `before` and `after` folders. `report.json` lists which slides changed, and the unsupported sentences that were refused.

## Use it with your own files

The full private product keeps briefings, people and permissions in a database, and has its own way to start. Follow [the runbook](../12-phase1-runbook.md). Do not put private files in the ad studio.
