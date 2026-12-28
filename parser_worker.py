"""Run native document readers under a separate resource budget on Linux."""

import asyncio
import json
import os
from pathlib import Path
import sys


def _read(job, files, args):
    from engineering_tools import EngineeringTools, check_deliverables, check_discipline
    from geometry_checks import check_geometry
    from reconciliation import reconcile

    if job == "reconcile":
        return reconcile(args, files)
    path, = files.values()
    if job == "inspect":
        return EngineeringTools(path.parent, path.parent).run(*args)
    if job == "contract":
        return check_deliverables(path, args)
    if job == "brief_table":
        from brief_table import check_brief_table
        return check_brief_table(path, args)
    if job == "geometry":
        return check_geometry(path, args)
    if job == "schedule":
        return check_discipline(path, args)
    if job == "link":
        from schedule_link import check_link
        return check_link(path, args)
    if job == "scenarios":
        from scenario_table import check_scenarios
        return check_scenarios(path, args)
    if job == "energy_balance":
        from energy_balance import check_balance
        return check_balance(path, args)
    if job == "resource_limits":
        from resource_limits import check_limits
        return check_limits(path, args)
    raise ValueError("Unknown parser job")


def _worker():
    # Third-party parsers may write a banner to stdout, even from native code.
    # Keep the JSON result on a separate descriptor for the lifetime of the child.
    response_fd = os.dup(sys.stdout.fileno())
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    # Do this before loading native code or any project document.
    if sys.platform.startswith("linux"):
        import resource
        for key, value in ((resource.RLIMIT_AS, 1792 * 1024**2),
                           (resource.RLIMIT_CPU, 35), (resource.RLIMIT_CORE, 0)):
            _, hard = resource.getrlimit(key)
            bound = min(value, hard) if hard != resource.RLIM_INFINITY else value
            resource.setrlimit(key, (bound, bound))
    job, paths, args = json.load(sys.stdin)
    try:
        data = _read(job, {k: Path(v) for k, v in paths.items()}, args)
        msg = json.dumps({"data": data}, default=str, allow_nan=False)
        if len(msg) > 10 * 1024**2:
            raise ValueError("Reduce the selected page or table range.")
    except Exception as exc:
        msg = json.dumps({"error": str(exc)[:500] or type(exc).__name__})
    with os.fdopen(response_fd, "wb") as channel:
        channel.write(msg.encode("utf-8"))


async def parse(job, files, args, *, timeout=45):
    """Only internally mirrored paths reach the parser. Never execute model-supplied code here."""
    if isinstance(files, Path):
        files = {"file": files}
    if not sys.platform.startswith("linux"):
        return await asyncio.to_thread(_read, job, files, args)
    # Do not pass API credentials or proxy settings to document readers.
    env = {key: os.environ[key] for key in ("PATH", "LD_LIBRARY_PATH", "TMPDIR") if key in os.environ}
    env.update(OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", OMP_NUM_THREADS="1",
               PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    payload = json.dumps([job, {k: str(p) for k, p in files.items()}, args]).encode()
    worker = await asyncio.create_subprocess_exec(
        sys.executable, str(Path(__file__).resolve()), env=env,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        data, _ = await asyncio.wait_for(worker.communicate(payload), timeout)
    except asyncio.TimeoutError:
        raise ValueError("Document verification timed out. Reduce the selected range.") from None
    finally:
        if worker.returncode is None:
            try:
                worker.kill()
            except ProcessLookupError:
                pass
            await worker.wait()
    if worker.returncode != 0:
        raise ValueError("Document parser failed or exceeded its resource limit.")
    result = json.loads(data)
    if "error" in result:
        raise ValueError(result["error"])
    return result["data"]


if __name__ == "__main__":
    _worker()
