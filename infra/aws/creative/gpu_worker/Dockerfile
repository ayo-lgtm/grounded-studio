FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1 \
    COMFYUI_URL=http://127.0.0.1:8188 \
    IDLE_SHUTDOWN_SECONDS=600 \
    MAX_JOB_SECONDS=900

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 python3-pip ffmpeg git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --no-cache-dir boto3==1.35.99

WORKDIR /app
COPY worker_daemon.py /app/worker_daemon.py

# Note: ComfyUI & pinned model weights are staged from the private S3 model cache bucket
# on boot or baked in a separate build stage after license review.
USER 1000:1000
CMD ["python3", "/app/worker_daemon.py"]
