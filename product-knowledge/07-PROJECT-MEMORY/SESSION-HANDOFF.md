Last recorded change: 2027-01-02T01:10:18+00:00
All listed local checks passed. Independent review is a separate step.
Current builder report
Actor: Claude
Change: Kokoro narration engine with word times, Wan 2.2 picture-to-video in the fal connection, logos on brands, oval and hand-drawn shapes
Decision: Kokoro runs directly on onnxruntime, without GPL speech packages
Goal: Act on the owner watching the demos: better voice, scripts and character motion
Limits: Kokoro word lists are not installed, so the studio does not offer it yet. Wan was tested only against a stand-in. Logos were not added by hand
Next: Improve the scripts the studio writes, then remake the Popmiles ad
Open: Voice and opening choice; word list download; paid test of Wan 2.2
Resume: Read founder/HANDOFF.md and quality/ACCEPTANCE_MATRIX.md rows A4, B1, B9
Why: The owner judged the demos okay, not good
Latest file changes: apps/engine/grounded/production/kokoro.py, apps/engine/grounded/production/voice.py, apps/engine/tests/test_kokoro.py, architecture/integrations/CREATIVE_RESOURCE_REGISTER.md, docs/guides/natural-voices.md, founder/HANDOFF.md, quality/ACCEPTANCE_MATRIX.md, scripts/prepare_kokoro.py, services/byok_gateway/README.md, services/byok_gateway/adapters/fal.py, services/byok_gateway/simulator.py, services/byok_gateway/tests/test_provider_center.py