"""Start the gateway on this computer: PYTHONPATH=services:. python -m byok_gateway"""
import os
import sys
import threading

import uvicorn

from .server import create_local_app


def stop_with_the_studio() -> None:
    """The studio holds our input open. When it closes for any reason, so do we."""
    sys.stdin.buffer.read()
    os._exit(0)


if __name__ == "__main__":
    if os.environ.get("BYOK_STOP_WITH_PARENT"):
        threading.Thread(target=stop_with_the_studio, daemon=True).start()
    uvicorn.run(create_local_app(), host="127.0.0.1", port=int(os.environ.get("BYOK_PORT", "8791")),
                access_log=False)
