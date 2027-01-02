# Runs with no network and no AWS credentials. Models, the job and the output folder are mounted in.
FROM python:3.13-slim-bookworm
ARG COMFY=908b255d84823bcd8449ce149bdd1ef3706a6490
ENV PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1
RUN apt-get update && apt-get install -y --no-install-recommends git libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
# ComfyUI v0.50.0, GPL-3.0, used as a separate program and not copied into the product.
RUN git init -q /comfy && cd /comfy && git remote add origin https://github.com/comfyanonymous/ComfyUI \
    && git fetch -q --depth 1 origin $COMFY && git checkout -q FETCH_HEAD \
    && pip install --no-cache-dir torch==2.16.0 torchvision==0.29.2 -r requirements.txt && rm -rf .git models
COPY run_job.py /comfy/run_job.py
RUN useradd -u 1000 worker && mkdir -p /comfy/models /comfy/user /comfy/temp /comfy/input /comfy/output \
    && chown -R worker /comfy/user /comfy/temp /comfy/input /comfy/output
USER worker
WORKDIR /comfy
ENTRYPOINT ["python", "/comfy/run_job.py"]
