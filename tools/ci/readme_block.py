"""Print the bash block of README.md that contains a text, to run it as it stands there.

python tools/ci/readme_block.py TEXT
"""

import re
import sys
from pathlib import Path

README = Path(__file__).parents[2] / "README.md"
blocks = re.findall(r"```bash\n(.*?)```", README.read_text(encoding="utf-8"), re.S)
found = [block for block in blocks if sys.argv[1] in block]
if len(found) != 1:
    sys.exit(f"{len(found)} blocks of {README} contain {sys.argv[1]!r}")
print(found[0], end="")
