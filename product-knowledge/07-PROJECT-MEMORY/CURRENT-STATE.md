Last recorded change: 2027-01-01T22:04:27+00:00
All listed local checks passed. Independent review is a separate step.
Current builder report
Actor: Claude
Change: Merged the campaign work and added its screens: campaign plan, versions, posts, calendar, exact approval, upload kits, results import and platform limits
Decision: Every detail an approval covers is shown and ticked; any later change withdraws it. Ayo set a 10 dollar monthly AWS limit, which does not cover paid video providers, so those stay at zero
Goal: Plan, schedule, approve and pack campaigns without publishing
Limits: Publishing, ads and spending are off. Instagram and Facebook run only on a simulator and have no connection screen. Results import was tried by test, not by hand
Next: Make the six demo projects and run the failure tests
Open: Live publishing needs Ayo's approval, a Meta app and a stored sign-in that survives a restart
Resume: Branch feat/local-ad-studio
Why: Ayo needs finished ads to become scheduled, approved posts that can be uploaded by hand
Latest file changes: .github/workflows/engine-tests.yml, apps/creative_studio/campaigns_api.py, apps/creative_studio/requirements.txt, apps/creative_studio/server.py, apps/creative_studio/studio_api.py, apps/creative_studio/tests/test_campaigns_api.py, apps/creative_studio/tests/test_studio_api.py, apps/creative_studio/web/studio/app.campaigns.js, apps/creative_studio/web/studio/app.css, apps/creative_studio/web/studio/app.js, apps/creative_studio/web/studio/index.html, apps/engine/grounded/campaigns/README.md, apps/engine/grounded/campaigns/__init__.py, apps/engine/grounded/campaigns/builder.py, apps/engine/grounded/campaigns/claims.py, apps/engine/grounded/campaigns/kits.py, apps/engine/grounded/campaigns/links.py, apps/engine/grounded/campaigns/media.py, apps/engine/grounded/campaigns/meta.py, apps/engine/grounded/campaigns/model.py, apps/engine/grounded/campaigns/presets.json, apps/engine/grounded/campaigns/presets.py, apps/engine/grounded/campaigns/results.py, apps/engine/grounded/campaigns/service.py, apps/engine/grounded/campaigns/simulator.py, apps/engine/grounded/campaigns/when.py, apps/engine/grounded/production/planner.py, apps/engine/tests/test_campaigns.py, quality/ACCEPTANCE_MATRIX.md