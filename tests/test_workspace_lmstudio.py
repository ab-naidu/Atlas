"""All LM Studio commands and all loopback requests are mocked."""

import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from deploy import workspace_lmstudio as lm


LOADED = {"identifier": lm.ALIAS, "modelKey": lm.MODEL}
LOAD = ["load", lm.MODEL, "--identifier", lm.ALIAS, "--context-length", "8192",
        "--parallel", "1", "--yes"]
STOP = ["server", "stop"]
UNLOAD = ["unload", lm.ALIAS]


@pytest.fixture(autouse=True)
def studio(monkeypatch):
    state = SimpleNamespace(installed=[{"type": "llm", "modelKey": lm.MODEL}],
                            models=[], running=False, port=1409, changes=[], fail=None)
    monkeypatch.setenv("ATLAS_MODEL_KEY", "private-test-value")
    monkeypatch.setenv("HTTPS_PROXY", "https://proxy.invalid")
    monkeypatch.setenv("LMS_HOST", "remote.invalid")
    monkeypatch.setattr(lm.shutil, "which", lambda name: "fake-cli")
    monkeypatch.setattr(lm.time, "sleep", lambda duration: None)
    state.http = Mock()
    state.reply = state.http.return_value.getresponse.return_value
    state.reply.status = 200
    state.reply.read.return_value = json.dumps({"data": [{"id": lm.ALIAS}]}).encode()
    monkeypatch.setattr(lm, "HTTPConnection", state.http)

    def run(command, **options):
        assert command[0] == "fake-cli" and not options["shell"]
        assert 0 < options["timeout"] <= 180 and options["stdin"] == subprocess.DEVNULL
        assert not set(options["env"]) & {"ATLAS_MODEL_KEY", "HTTPS_PROXY", "LMS_HOST"}
        args = command[1:]
        result = None
        if args == ["ls", "--json"]:
            result = state.installed
        elif args == ["ps", "--json"]:
            result = state.models
        elif args == ["server", "status", "--json"]:
            result = {"running": state.running, "port": state.port}
        else:
            state.changes.append(args)
            if args == state.fail:
                return subprocess.CompletedProcess(command, 1, b"private-test-value")
            if args == LOAD:
                state.models.append(LOADED.copy())
            elif args[:2] == ["server", "start"]:
                assert args[2:5] == ["--bind", "127.0.0.1", "--port"]
                state.running, state.port = True, int(args[-1])
            elif args == STOP:
                state.running = False
            elif args == UNLOAD:
                state.models.remove(LOADED)
            else:
                pytest.fail(f"Unexpected LM Studio command {args}")
        return subprocess.CompletedProcess(command, 0, json.dumps(result).encode())

    state.run = Mock(side_effect=run)
    monkeypatch.setattr(lm.subprocess, "run", state.run)
    return state


@pytest.mark.parametrize("configured,port", [(1409, 1409), (None, 1234), (70000, 1234)])
def test_start_loopback_and_release_only_our_resources(studio, configured, port):
    other = {"identifier": "other", "modelKey": "unrelated"}
    studio.models.append(other)
    studio.port = configured
    with lm.local_gemma() as profile:
        assert profile.name == lm.ALIAS and profile.base == f"http://127.0.0.1:{port}/v1"
        assert profile.structured and profile.key == "local" and profile.public()["local"]
        assert profile.incoming == profile.outgoing == profile.cap == 0
        studio.http.assert_called_once_with("127.0.0.1", port, timeout=3)
        studio.http.return_value.request.assert_called_once_with("GET", "/v1/models")
        studio.http.return_value.close.assert_called_once()
    assert studio.changes == [LOAD, ["server", "start", "--bind", "127.0.0.1", "--port", str(port)],
                              STOP, UNLOAD]
    assert studio.models == [other] and not studio.running


@pytest.mark.parametrize("running", [True, False])
def test_existing_model_is_never_unloaded_even_on_interrupt(studio, running):
    studio.running = running
    studio.models = [LOADED.copy()]
    with pytest.raises(KeyboardInterrupt):
        with lm.local_gemma():
            raise KeyboardInterrupt
    assert studio.models == [LOADED] and studio.running is running
    assert studio.changes == ([] if running else [
        ["server", "start", "--bind", "127.0.0.1", "--port", "1409"], STOP])


def test_missing_cli_and_missing_installed_weights(studio, monkeypatch):
    studio.installed = [{"type": "embedding", "modelKey": lm.MODEL}]
    with pytest.raises(ValueError, match="not installed"):
        with lm.local_gemma():
            pytest.fail()
    assert not studio.changes and not studio.http.called
    monkeypatch.setattr(lm.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="CLI not found"):
        with lm.local_gemma():
            pytest.fail()
    assert studio.run.call_count == 1


@pytest.mark.parametrize("models", [[], [{**LOADED, "identifier": "other"}],
                                    [{**LOADED, "modelKey": "other"}], [LOADED, LOADED]])
def test_active_server_requires_unambiguous_alias(studio, models):
    studio.running, studio.models = True, models
    with pytest.raises(ValueError):
        with lm.local_gemma():
            pytest.fail()
    assert not studio.changes and not studio.http.called


@pytest.mark.parametrize("status,body", [(302, b""), (401, b"private-test-value"),
                                          (200, b"bad json"), (200, b'{"data":[{"id":"other"}]}')])
def test_failed_loopback_verification_never_follows_redirect_and_cleans_up(studio, status, body):
    studio.reply.status, studio.reply.read.return_value = status, body
    with pytest.raises(ValueError, match="loopback") as failure:
        with lm.local_gemma():
            pytest.fail()
    assert "private-test-value" not in str(failure.value)
    assert studio.http.call_count == 1 and studio.changes[-2:] == [STOP, UNLOAD]


def test_failed_start_unloads_only_new_alias(studio):
    studio.fail = ["server", "start", "--bind", "127.0.0.1", "--port", "1409"]
    with pytest.raises(ValueError) as failure:
        with lm.local_gemma():
            pytest.fail()
    assert "private-test-value" not in str(failure.value)
    assert studio.changes == [LOAD, studio.fail, UNLOAD]


def test_unavailable_preexisting_server_is_left_alone(studio):
    studio.running, studio.models = True, [LOADED]
    studio.http.return_value.request.side_effect = ConnectionRefusedError("private-test-value")
    with pytest.raises(ValueError, match="loopback"):
        with lm.local_gemma():
            pytest.fail()
    assert 1 <= studio.http.call_count <= 6
    assert not studio.changes


def test_replaced_session_is_never_stopped(studio, capsys):
    with lm.local_gemma():
        studio.models = [{**LOADED, "modelKey": "other"}]
        studio.port = 4321
    assert STOP not in studio.changes and UNLOAD not in studio.changes
    assert "manually" in capsys.readouterr().err


@pytest.mark.parametrize("result", [subprocess.TimeoutExpired("private-test-value", 3),
                                    subprocess.CompletedProcess("fake-cli", 0, b"private-test-value")])
def test_cli_errors_do_not_echo_diagnostics(studio, result):
    studio.run.side_effect = [result]
    with pytest.raises(ValueError) as failure:
        with lm.local_gemma():
            pytest.fail()
    assert "private-test-value" not in str(failure.value) and not studio.http.called
