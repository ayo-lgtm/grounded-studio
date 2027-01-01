Last recorded change: 2027-01-01T23:19:38+00:00
All listed local checks passed. Independent review is a separate step.
Current builder report
Actor: Claude
Change: Brands screen; guided setup for a video service the studio does not know; backup, restore and footage deletion; chart scene and six demonstration projects; private briefing demo from a spreadsheet; totals file for the owner; three guides; layout fixes for square and wide ads; GitHub checks now run on feature branches
Decision: Tall footage in shorter frames keeps its upper part. A key check is only believed if the same page refuses a wrong key
Goal: Fill the gaps between a working ad studio and the full founder brief
Limits: Demo videos were checked as still frames and loudness readings, not watched at normal speed with sound. The guided provider setup has never met a real service. No Safari or real phone. The private stack test cannot run on this computer because it has no Postgres or Redis
Next: Read the GitHub checks, finish the failure tests, then prepare the release and the handoff
Open: No provider keys, no approved paid video budget, Kokoro voice download not approved, logos cannot be added from the Brands screen
Resume: Run python studio.py, open quality/ACCEPTANCE_MATRIX.md, and continue from the rows marked partial
Why: The brief asks for saved brands, an adapter wizard, recovery, demonstrations with evidence and reporting without private details
Latest file changes: .github/workflows/engine-tests.yml, README.md, apps/engine/grounded/campaigns/media.py, apps/engine/grounded/production/scenes.py, docs/guides/make-my-first-ad.md, docs/guides/private-briefing.md