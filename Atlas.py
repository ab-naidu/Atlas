"""Start the interactive Atlas Caliper demo from the repository root."""

from pathlib import Path
import subprocess
import sys


def launch():
    try:
        from deploy.__main__ import main
    except ModuleNotFoundError as exc:
        if exc.name not in {"pint", "openpyxl"}:
            raise
        # A Windows file association or 'py' can select the base interpreter
        # even when this checkout already has a working environment.
        script = Path(__file__).resolve()
        env = script.parent / ".venv"
        python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        if python.is_file() and Path(sys.prefix).resolve() != env.resolve():
            return subprocess.call([str(python), str(script), *sys.argv[1:]])
        print(
            f"Missing {exc.name}. From the Atlas folder run:\n"
            "uv run --python 3.12 --with-requirements deploy/requirements.lock python Atlas.py",
            file=sys.stderr,
        )
        return 2
    return main(["web", *sys.argv[1:]])


if __name__ == "__main__":
    try:
        sys.exit(launch())
    except KeyboardInterrupt:
        sys.exit(130)
