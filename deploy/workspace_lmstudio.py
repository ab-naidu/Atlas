"""Opt-in, local-only Gemma session. Use installed weights and leave prior sessions alone."""

from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
import os
import shutil
import subprocess
import sys
import time

from deploy.history import decode
from deploy.workspace_agents import Profile


MODEL = "google/gemma-3-4b"
ALIAS = "atlas-caliper-gemma"
HOST = "127.0.0.1"
_INVALID = "Could not read local LM Studio status. Open LM Studio and check the lms CLI."
_VERIFY = "The loopback LM Studio API did not confirm atlas-caliper-gemma. Check the local server."


def _run(cli, *args):
    # Do not inherit provider credentials, remote LM Studio targets or proxy settings.
    keep = ("PATH", "HOME", "USER", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT", "WINDIR",
            "TMP", "TEMP", "TMPDIR", "LANG", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR")
    try:
        result = subprocess.run([cli, *args], env={k: os.environ[k] for k in keep if k in os.environ},
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                shell=False, timeout=180 if args[0] == "load" else 25)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("LM Studio did not respond. Check the local application and retry.") from None
    if result.returncode:
        raise ValueError("The local LM Studio command failed. Check the model, available memory and server port.")
    if args[-1] == "--json":
        try:
            return decode(result.stdout)
        except (ValueError, RecursionError):
            raise ValueError(_INVALID) from None


def _models(cli, command):
    items = _run(cli, command, "--json")
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError(_INVALID)
    return items


def _loaded(cli):
    matches = [item.get("modelKey") for item in _models(cli, "ps") if item.get("identifier") == ALIAS]
    if matches and matches != [MODEL]:
        raise ValueError("The atlas-caliper-gemma identifier is already in use. Check LM Studio's loaded models.")
    return bool(matches)


def _status(cli):
    info = _run(cli, "server", "status", "--json")
    if not isinstance(info, dict) or type(info.get("running")) is not bool:
        raise ValueError(_INVALID)
    port = info.get("port")
    if type(port) is not int or not 1 <= port <= 65535:
        if info["running"]:
            raise ValueError(_INVALID)
        port = 1234
    return info["running"], port


def _verify(port):
    # HTTPConnection talks directly to the specified host, without proxy discovery or redirects.
    for attempt in range(6):
        conn = HTTPConnection(HOST, port, timeout=3)
        try:
            conn.request("GET", "/v1/models")
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError
            raw = response.read(1024**2 + 1)
            if len(raw) > 1024**2:
                raise ValueError
            items = decode(raw)["data"]
            if not isinstance(items, list) or sum(item["id"] == ALIAS for item in items) != 1:
                raise ValueError
            return
        except (OSError, HTTPException):
            if attempt == 5:
                raise ValueError(_VERIFY) from None
            time.sleep(.25)
        except (KeyError, TypeError, ValueError, RecursionError):
            raise ValueError(_VERIFY) from None
        finally:
            conn.close()


@contextmanager
def local_gemma():
    """Yield a zero-price, loopback-only profile for the locally installed Gemma 3 4B."""
    cli = shutil.which("lms.exe" if os.name == "nt" else "lms")
    if not cli:
        raise ValueError("LM Studio CLI not found. Install LM Studio and add lms to PATH.")
    installed = _models(cli, "ls")
    if not any(m.get("type") == "llm" and m.get("modelKey") == MODEL for m in installed):
        raise ValueError("Gemma 3 4B is not installed locally. Add google/gemma-3-4b in LM Studio first.")
    running, port = _status(cli)
    loaded = _loaded(cli)
    if running and not loaded:
        raise ValueError("The running LM Studio server needs google/gemma-3-4b loaded as atlas-caliper-gemma.")
    own_model = own_server = False
    try:
        if not loaded:
            _run(cli, "load", MODEL, "--identifier", ALIAS, "--context-length", "8192",
                 "--parallel", "1", "--yes")
            own_model = True
            if not _loaded(cli) or _status(cli)[0]:
                raise ValueError("LM Studio state changed during setup. Check the local model and server.")
        if not running:
            _run(cli, "server", "start", "--bind", HOST, "--port", str(port))
            own_server = True
        _verify(port)
        yield Profile(ALIAS, f"http://{HOST}:{port}/v1", "local", 0, 0, 0, structured=True)
    finally:
        if own_server or own_model:
            try:
                if _loaded(cli):
                    if own_server and _status(cli) == (True, port):
                        _run(cli, "server", "stop")
                    if own_model:
                        _run(cli, "unload", ALIAS)
            except ValueError:
                print("Check LM Studio manually. Atlas could not confirm cleanup of its local session.",
                      file=sys.stderr)
