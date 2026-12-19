import sys
from pathlib import Path

# Let tests import the project's modules (agents, tools, ...) from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
