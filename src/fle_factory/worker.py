import json
import selectors
import subprocess
import sys

from .core import ROOT, PipelineError


class FLEWorker:
    def __init__(self, task_id, directory):
        self.log = (directory / "fle.log").open("w")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "fle_factory.fle_worker", task_id],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.log,
            text=True,
            cwd=ROOT,
        )
        try:
            if not self.read(180).get("ready"):
                raise PipelineError("FLE worker did not initialize")
        except BaseException:
            self.close()
            raise

    def read(self, timeout):
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            if not selector.select(timeout):
                self.process.kill()
                self.process.wait()
                raise PipelineError("FLE verifier timeout; process terminated")
        line = self.process.stdout.readline()
        if not line:
            raise PipelineError("FLE worker exited; see fle.log")
        response = json.loads(line)
        if "error" in response:
            raise PipelineError(response["error"])
        return response

    def verify(self, timeout=300):
        self.process.stdin.write(json.dumps({"operation": "verify"}) + "\n")
        self.process.stdin.flush()
        return self.read(timeout)

    def close(self):
        if self.process.poll() is None:
            try:
                self.process.stdin.write('{"operation":"close"}\n')
                self.process.stdin.flush()
                self.process.wait(timeout=10)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                self.process.kill()
                self.process.wait()
        for stream in (self.process.stdin, self.process.stdout, self.log):
            stream.close()
