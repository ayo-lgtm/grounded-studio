"""Start the gateway on this computer: PYTHONPATH=services:. python -m byok_gateway"""
import os

import uvicorn

from .server import create_local_app

if __name__ == "__main__":
    uvicorn.run(create_local_app(), host="127.0.0.1", port=int(os.environ.get("BYOK_PORT", "8791")),
                access_log=False)
