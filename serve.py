"""PLE WebSocket entry point. The evaluator supplies the port and model settings."""

import os

# Limit native thread pools before importing any numerical package.
for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[name] = "1"

import taskbridge
from harness import solve


if __name__ == "__main__":
    taskbridge.run(solve)
