"""PLE WebSocket entry point. The evaluator supplies the port and model settings."""

import taskbridge
from harness import solve


if __name__ == "__main__":
    taskbridge.run(solve)
