# Setup and verification • 1.0

Use a trusted local Git root with Python 3.10+, Git and OpenSSH supporting ssh-keygen -Y. Use python instead of python3 where appropriate. For a new project run git init. For an existing one use a backup branch. Unzip outside the project. Copy the framework including hidden files and merge instructions without replacing existing rules. Do not copy the blank dashboard over existing work.

## Upgrade from 0.2

Stop old tasks and archive the previous folder outside the working tree. Keep founder notes, prior reports and decisions. Import a copy of the previous history.jsonl under 16-AUDIT-HISTORY/legacy.jsonl. Retain other previous generated views in a separate archive. Merge the new framework code, manifest and agent instructions. Replace old generated views only after backing them up. Summarize open decisions in the first new handoff. Old history is reference material, not signed evidence. Review git diff before committing. No automatic migration runs.

## Commands

Run from the project root. Each line below follows python3 -I .product-framework/loop.py

- start prints the current handoff and refreshes views.
- on starts a detached monitor. Check .git/founder-loop/health for a recent successful scan. off requests shutdown. Wait one scan before starting again. watch runs in the foreground when the stop file is absent. Restart after shutdown or reboot. Use one monitor and one writer per checkout.
- sync refreshes generated reports once. save reads the handoff JSON from standard input. See AGENTS.md. Generated pages are overwritten on sync. Edit requirements and source notes instead.
- test REQ-1 explicitly executes each mapped Python driver with a 90 second timeout per driver. Review scripts and dependencies first. Drivers are ordinary code with local access. Use a disposable environment with synthetic data and no production credentials. A driver can call a project test runner or exercise local HTTP or browser behavior. Propagate failed assertions with nonzero exit codes. No project tests execute through the watcher.
- check verifies current files, event chain and rendered views. A clean check can have open issues. review additionally requires linked files, a current handoff and successful test records for all listed requirements. It emits a review challenge. Only gate verifies the detached signature.
- install installs the optional strict pre-commit hook in this checkout. Configure review first. It refuses existing hooks or a custom hooks path. It blocks partial staging and requires signed checkpoints. Remove only the hook it installed to uninstall. Git hooks can be bypassed. Instruction files are guidance.

## Independent release review

The reviewer must control their own private SSH signing key on a separate machine. Keep an allowed signers file OUTSIDE the checkout containing one line of the form “reviewer ssh-ed25519 PUBLIC_KEY_MATERIAL” with the actual public key. Configure FOUNDER_SIGNERS as its absolute path in the trusted runner. Without that variable the default is .git/founder-loop/allowed_signers. No keys ship here.

Use an independently stored, reviewed copy of loop.py. From a clean copy of the proposed Git tree inspect the diff and original requests against the trusted base. Confirm every material change is covered. Verify the test drivers really exercise the conditions, repeat them independently in isolation, and compare the results and explanations. Record concerns in a handoff and request corrections if needed. Do not sign a stale, incomplete or misleading report. Do not run untrusted project code where the signing key is accessible.

On a trusted review machine use a POSIX shell with byte-preserving redirection. Replace /trusted with a directory outside the project. Use a new challenge filename per review.

    python3 -I /trusted/loop.py review > /trusted/challenge
    ssh-keygen -Y sign -f /trusted/reviewer_key -n founder-loop /trusted/challenge

Return only challenge.sig as product-knowledge/14-VERIFICATION/review.sig. Include it in the candidate commit. Re-run gate after staging. Any later event invalidates the approval. Keep protected copies of accepted commits and signatures off the agent machine. Trust the first baseline only after manual inspection.

For a required server check use a clean checkout with full history, reviewed Python and Git, no project credentials and read-only trusted verifier and signers configured independently. Set BASE_SHA from the trusted target branch, never candidate input. Run:

    python3 -I /trusted/loop.py gate "$BASE_SHA"

Require success in branch policy outside the repository. Do not execute candidate workflows with privileged access. The base must already contain events.jsonl. The verifier checks the prior audit prefix and the signature over the latest chained entry. It cannot prevent a local administrator rewriting an unsigned history or replacing the local verifier. A fresh clone has no trusted local anchor. Persistent trust requires the protected base and external signer.

## Scope

The monitor polls approximately every three seconds plus scan time. It reads file contents to hash them, which can be expensive for large projects. It stores filenames, hashes and entered summaries, not file bodies. It misses edits reverted between scans, empty directories and permission-only changes. Git-ignored untracked files, .env* files, common key extensions, __pycache__, generated reports, review signature and temporary outputs are outside the source inventory. Tracked files may still include sensitive names. Avoid secrets and private paths. Symlinks and nested repositories are unsupported. Use consistent line endings, Python version and file paths across machines.

Any monitored change requires a fresh handoff and signature. Unmapped ordinary Markdown edits retain test results. List Markdown used as application input in sources. Code changes conservatively expire every result. Folder 20 lists declared feature dependencies, Python imports and common JavaScript and TypeScript import patterns. Dynamic dependencies and other languages require manual review. Only mapped behavior is checked. The review does not prove complete test coverage, live operation, costs, or human identity beyond possession of the trusted signing key. The dashboard does not authenticate itself. A clean external gate is the release signal. If verification fails, preserve a copy, compare with the last protected baseline and investigate before restoring. Never discard the anchor to silence an error.

Run python3 .product-framework/selftest.py only in the blank template to exercise a temporary sample repository and disposable test credentials.

## 1.0 evidence protocol

Record founder-approved examples under expected. Put the builder's predictions in claims, independently of what the driver observes. Each test driver prints one UTF-8 JSON object containing named synthetic observations, up to 8192 bytes. Use a distinct key for each case across all drivers in a requirement. Print diagnostic messages to stderr. Observations become permanent audit data. Never use personal or secret inputs. Do not copy expected values into the observed output. Call the actual application functions. See folder 12.

The three maps must match exactly, including case names and JSON types. Disagreement blocks the review request even if the process exited successfully. The comparison checks these finite examples only. An explicit “always returns null” statement also conflicts with any non-null output. Other prose is marked unverified. An independent reviewer still needs to check that the tests exercise the stated intent, that no important cases are missing and that the explanation matches the code. A green result does not prove an arbitrary sentence.

Upgrading 0.3 on a backup branch? Preserve the entire prior history, signer files and project records, merge the rules and update the verifier and test drivers together. Add expected and claims to every record. Start, save a new handoff, rerun all tests and get a new signature. Old pass records cannot satisfy the new protocol. Keep a protected copy of the previous verifier and signed baseline.

## Interpreting explanations in 1.0

The dashboard generates individual sentences from measured cases. A narrow additional check can disprove statements such as “always returns false” or “never produces null” when tested cases contradict those words. It recognizes always/never with return, produce or output and simple JSON values. It cannot establish that a statement holds for all inputs. Arbitrary prose, deployment claims and external side effects still require review. Run python3 .product-framework/meaning_test.py for phrase and duplicate-key checks. Use forward slashes for paths on Windows. Preserve LF line endings across checkouts.

## 1.0 local code graph and optional SpannerCG

Run from the Git root, after the setup above.

    python3 -I .product-framework/loop.py recall booking
    python3 -I .product-framework/loop.py impact src/booking.ts
    python3 -I .product-framework/loop.py sync

The monitor refreshes folder 20 and the dashboard. The graph resolves common Python and relative JS/TS imports, index files and @/ paths under src. Impact walks reverse dependencies, declared requirements and likely test names. Query before deleting or renaming files. The automatic report shows the latest scan, not a cumulative branch diff. Dynamic routing, aliases, deleted edges and generated code may be missed. Function references are file and line hints, not execution traces. Recall searches the latest requirements, saved handoffs and function names by keyword. It ranks up to eight results. No embeddings, network or special database are needed.

Optional integration for users with an approved, indexed SpannerCG backend:
https://codelabs.developers.google.com/spannercg-code-graphs-ai-agents

Use Spanner Omni locally or an independently approved cloud instance. Review indexing scope, source retention and charges before configuring any external service. The template never provisions a database, installs the CLI, publishes source, or syncs an external index. Set FOUNDER_SPANNERCG in your shell to the exact approved repo name, e.g. demo/app. Verify the CLI's configured backend and index revision before using it. Run commands individually:

    python3 -I .product-framework/loop.py spanner demo/app impact book
    python3 -I .product-framework/loop.py spanner demo/app callers book
    python3 -I .product-framework/loop.py spanner demo/app affected src/booking.ts

These read-only queries pass through the installed spannercg CLI. Review their output with the local graph and record differences in a handoff. Unset the variable to disable. External results never certify a feature. Run .product-framework/graph_test.py with Python for a simulated CLI check. A real backend must be tested separately.
