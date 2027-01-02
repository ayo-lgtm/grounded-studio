#!/bin/bash
# Runs in CodeBuild, which has internet access and no GPU. Checks and stores the models and
# the worker image, so the GPU is never paid to wait for a slow download.
set -euo pipefail
: "${STORE:?}"
cat > list.py <<'P'
import json
d = json.load(open("models.json"))
for f in d["files"]:
    print(f["path"], f["sha256"], d["repos"][f["repo"]] + f.get("source", f["path"]))
P
python3 list.py > list.txt
while read -r path sum url; do
  if aws s3api head-object --bucket "$STORE" --key "models/$path" --query Metadata.sha256 --output text 2>/dev/null | grep -qx "$sum"; then
    echo "already stored: $path"; continue
  fi
  curl -fsSL --retry 5 --retry-all-errors -C - -o file "$url"
  echo "$sum  file" | sha256sum -c -
  aws s3 cp --only-show-errors --metadata "sha256=$sum" file "s3://$STORE/models/$path"
  rm file
done < list.txt
if [ -n "${MODELS_ONLY:-}" ]; then echo "staged models only"; exit 0; fi  # the stored image is kept
docker build -t grounded-gpu .
docker save grounded-gpu | aws s3 cp --only-show-errors --expected-size 20000000000 - "s3://$STORE/image/worker.tar"
echo "staged"
