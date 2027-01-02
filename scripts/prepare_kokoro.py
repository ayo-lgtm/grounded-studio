"""Check the downloaded Kokoro model and widen its numbers, so it cannot overflow on an ordinary processor.

The compact file (163 MB) gives broken sound on some lines here. The same numbers at full width do not.
Downloads nothing. Needs the onnx package from requirements-test.txt.
"""
import hashlib
import sys
from pathlib import Path

COMPACT = "220724d5c5e0cc01be30f38faa6cf0c895a7cde6e7773e91db2973c8c7e5123c"


def main(folder: Path) -> int:
    source, out = folder / "model_fp16.onnx", folder / "model_full.onnx"
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != COMPACT:
        print(f"{source} is missing or is not the file we checked. See docs/guides/natural-voices.md.")
        return 1
    import numpy as np
    import onnx
    from onnx import TensorProto, numpy_helper

    def widen(t):
        if t.data_type == TensorProto.FLOAT16:
            t.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(t).astype(np.float32), t.name))

    def walk(graph):
        for t in graph.initializer:
            widen(t)
        for v in [*graph.input, *graph.output, *graph.value_info]:
            if v.type.tensor_type.elem_type == TensorProto.FLOAT16:
                v.type.tensor_type.elem_type = TensorProto.FLOAT
        for node in graph.node:
            for a in node.attribute:
                if a.HasField("t"):
                    widen(a.t)
                if a.HasField("g"):
                    walk(a.g)
                for g in a.graphs:
                    walk(g)
                if a.name in ("to", "dtype") and a.i == TensorProto.FLOAT16:
                    a.i = TensorProto.FLOAT

    model = onnx.load(str(source))
    walk(model.graph)
    part = out.with_suffix(".part")
    onnx.save(model, str(part))
    part.replace(out)
    print(f"Ready: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data/models/kokoro-dd4401a"))
