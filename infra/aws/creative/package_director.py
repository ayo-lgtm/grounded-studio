from pathlib import Path
from textwrap import indent

root = Path(__file__).parent
print((root / "director.yaml").read_text().replace(
    "          # INSERT_DIRECTOR", indent((root / "director.py").read_text(), " " * 10)))
