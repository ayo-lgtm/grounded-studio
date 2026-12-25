# 22 — Optional Google Colab Compute (Non-Production Only)

- **Primary Production Infrastructure:** AWS (`us-east-2`, `infra/aws/creative/`).
- **Colab Role:** Strictly optional, founder-initiated **research, model compatibility testing, and synthetic GPU benchmarking** while awaiting AWS GPU quota approval (Case `179820197800523`).
- **Entitlement & Terms Boundaries:**
  - Do NOT assume a consumer Google AI / Colab subscription grants unattended backend hosting, guaranteed GPU availability, REST API access, or commercial SLA rights.
  - Never upload confidential briefings, customer data, or BYOK secrets to Colab.
  - Record measured VRAM, step time, and quality notes back into `ai/models/registry.json` manually.
- **Usage:**
  ```bash
  python3 -c "from pathlib import Path; import sys; sys.path.insert(0, 'infra/aws/creative'); from colab_bridge import ColabBenchmarkSpec, write_benchmark_notebook; write_benchmark_notebook(ColabBenchmarkSpec('wan2.2-ti2v-5b'), Path('out/wan22_bench.ipynb'))"
  ```
