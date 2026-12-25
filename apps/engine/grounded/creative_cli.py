"""Private operator CLI: one clip per invocation, no automatic retries."""
import argparse
import json
import os
from pathlib import Path

from . import guard
from .policy import assert_runtime
from .creative_video import CreativeVideo

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workflow", required=True, type=Path)
    parser.add_argument("--prompt-node", required=True)
    parser.add_argument("--seed-node", required=True)
    parser.add_argument("--image-node", help="LoadImage node in the approved I2V workflow")
    parser.add_argument("--reference", help="Already staged ComfyUI input filename")
    parser.add_argument("--prompt-file", required=True, type=Path)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--submit", action="store_true", help="Explicitly authorize one GPU generation")
    args = parser.parse_args()
    if not args.submit:
        parser.error("use --submit to authorize one generation")
    if args.output.exists() or args.output.suffix.lower() != ".mp4":
        parser.error("output must be a new MP4 path")
    if not 1 <= args.timeout <= 1800:
        parser.error("timeout must be 1–1800 seconds")
    endpoint = os.environ.get("GROUNDED_COMFYUI_URL", "")
    policy = assert_runtime(("CREATIVE_GPU", endpoint))
    guard.install(policy)
    client = CreativeVideo(endpoint)
    graph = json.loads(args.workflow.read_text(encoding="utf-8"))
    prompt = args.prompt_file.read_text(encoding="utf-8")
    job = client.submit(graph, prompt_node=args.prompt_node, seed_node=args.seed_node,
                        prompt=prompt, seed=args.seed, image_node=args.image_node,
                        reference=args.reference)
    print("GPU job:", job, flush=True)
    client.download(client.wait(job, args.timeout), args.output)
    print("Clip saved.")

if __name__ == "__main__":
    main()
