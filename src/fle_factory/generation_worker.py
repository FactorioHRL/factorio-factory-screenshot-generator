import json
from pathlib import Path
import subprocess
import sys

from .core import ROOT, PipelineError, write_json
from .tasks import load_tasks


def generate_bounded(task_id, catalog_path, scale, target, timeout=180):
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "fle_factory.generation_worker",
                task_id,
                str(catalog_path),
                str(scale),
                str(target),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or b""
        error = exc.stderr or b""
        if isinstance(output, bytes):
            output = output.decode(errors="replace")
        if isinstance(error, bytes):
            error = error.decode(errors="replace")
        (target.parent / "generator.log").write_text(
            output + error + f"\nGeneration timeout: {timeout}s\n"
        )
        raise PipelineError(f"Generator exceeded {timeout}s; see generator.log") from exc
    (target.parent / "generator.log").write_text(result.stdout + result.stderr)
    if result.returncode:
        raise PipelineError("Generator failed; see generator.log")
    return json.loads(target.read_text())


def main():
    from .generator import generate

    task_id, catalog, scale, output = sys.argv[1:]
    write_json(
        Path(output),
        generate(load_tasks()[task_id], json.loads(Path(catalog).read_text()), float(scale)),
    )


if __name__ == "__main__":
    main()
