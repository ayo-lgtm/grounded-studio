"""Campaign planning, calendar, approvals, upload kits, mocked Meta integration and results import.

Nothing in this package opens a network connection. Publishing, ad activation and spending are off:
the Meta client only runs against the simulator in ``simulator.py`` and refuses any other transport.
"""
