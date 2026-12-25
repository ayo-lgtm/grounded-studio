# One record per request

Replace [] in requirements.json with a list like this. Keep the original words.
Use real paths, list other IDs under depends, and state unknowns explicitly.
A pending feature may name expected files. Missing paths will block review.

    [{"id":"REQ-1","intent":"Only paying members can download","acceptance":"A paid request succeeds and a free direct request is rejected","explanation":"The server checks membership before sending a report","data":"Membership status from the user account","cost":"Unknown until hosting is measured","risk":"Shared download links may bypass the check","manual":"Try the same link with a free and paid test account","sources":["access.py"],"tests":["probe.py"],"depends":[]}]

In the record above, add these two fields before running tests.

    "expected": {"paid download": true, "free download": false},
    "claims": {"paid download": true, "free download": false}

Example probe.py for a project with an allowed function in access.py

    import json
    from access import allowed
    print(json.dumps({"paid download": allowed(True), "free download": allowed(False)}))

The dashboard compares the founder's expectation, the builder's prediction and the measured result. Start with at least one successful and one rejected example where relevant.
