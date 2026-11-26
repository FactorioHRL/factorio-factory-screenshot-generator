#!/usr/bin/env python3
"""Build the isolated Xvfb/Mesa runtime without sudo or host package changes."""

import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
subprocess.run(
    ["docker", "build", "-f", "Dockerfile.renderer", "-t", "fle-factory-renderer:local", "."],
    cwd=ROOT,
    check=True,
)
image = subprocess.check_output(
    ["docker", "image", "inspect", "fle-factory-renderer:local", "--format", "{{.Id}}"], text=True
).strip()
(ROOT / ".runtime").mkdir(exist_ok=True)
(ROOT / ".runtime/renderer-image.json").write_text(json.dumps({"image": image}) + "\n")
print(f"Renderer runtime pinned locally: {image}")
