"""Orca state, layer ownership, and exact-terminal focus."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from pathlib import Path

import pytest

from freemicro import cli, focus
from freemicro.agentkeys import AgentKeysConfig, AgentSlot
from freemicro.input.actions import RecordingBackend
from freemicro.integrations import orca
from freemicro.state.engine import AgentState, DEFAULT_DECAY


@pytest.fixture(autouse=True)
def empty_orca_cache(monkeypatch):
    orca.clear_cached_sessions()
    orca._publish_active(False)
    monkeypatch.delenv("FREEMICRO_ORCA_COMMAND", raising=False)
    monkeypatch.delenv("ORCA_CLI_COMMAND", raising=False)
    monkeypatch.delenv("ORCA_DEV_REPO_ROOT", raising=False)
    yield
    orca.clear_cached_sessions()
    orca._publish_active(False)


def _worktrees(*agents, unread=True):
    return {
        "worktrees": [
            {
                "path": "/code/orca-project",
                "displayName": "Orca Project",
                "worktreeId": "repo-1::/code/orca-project",
                "unread": unread,
                "agents": list(agents),
            }
        ]
    }


def _agent(state="working", pane="tab-1:leaf-1", **fields):
    return {"paneKey": pane, "state": state, **fields}


def _terminals(handle="term_abc-123", connected=True):
    return {
        "terminals": [
            {
                "tabId": "tab-1",
                "leafId": "leaf-1",
                "handle": handle,
                "connected": connected,
                "worktreeId": "repo-1::/code/orca-project",
            }
        ]
    }


def test_orca_states_become_focusable_freemicro_sessions():
    sessions = orca.sessions_from_results(
        _worktrees(_agent(taskTitle="Ship the adapter")),
        _terminals(),
        observed_at=100.0,
    )
    assert len(sessions) == 1
    session = sessions[0]
    assert session.state == AgentState.WORKING
    assert session.cwd == "/code/orca-project"
    assert session.title == "Ship the adapter"
    assert session.term_program == "Orca"
    assert session.term_session == "term_abc-123"


@pytest.mark.parametrize(
    ("orca_state", "unread", "expected"),
    [
        ("working", False, AgentState.WORKING),
        ("blocked", False, AgentState.WAITING),
        ("waiting", False, AgentState.WAITING),
        ("done", True, AgentState.DONE),
        ("done", False, AgentState.IDLE),
        ("failed", False, AgentState.ERROR),
    ],
)
def test_orca_state_mapping_preserves_unread_done(orca_state, unread, expected):
    sessions = orca.sessions_from_results(
        _worktrees(_agent(orca_state), unread=unread),
        _terminals(),
        observed_at=100.0,
    )
    assert sessions[0].state == expected


def test_archived_and_malformed_rows_are_ignored():
    worktrees = _worktrees(_agent())
    worktrees["worktrees"].append({"path": "/bad", "agents": "not-a-list"})
    worktrees["worktrees"].append(
        {"path": "/archived", "isArchived": True, "agents": [_agent()]}
    )
    sessions = orca.sessions_from_results(
        worktrees, _terminals(), observed_at=100.0
    )
    assert [session.cwd for session in sessions] == ["/code/orca-project"]


def test_idle_pinned_workspace_keeps_a_focusable_muscle_memory_slot():
    worktrees = _worktrees(unread=False)
    worktree = worktrees["worktrees"][0]
    worktree.update({"isPinned": True, "status": "active"})
    sessions = orca.sessions_from_results(
        worktrees, _terminals(), observed_at=100.0
    )
    assert len(sessions) == 1
    assert sessions[0].state == AgentState.IDLE
    assert sessions[0].term_session == "term_abc-123"


def test_unpinned_idle_workspace_does_not_take_an_agent_key():
    worktrees = _worktrees(unread=False)
    worktrees["worktrees"][0]["status"] = "active"
    assert orca.sessions_from_results(
        worktrees, _terminals(), observed_at=100.0
    ) == ()


def test_bad_terminal_handle_falls_back_to_activating_orca():
    session = orca.sessions_from_results(
        _worktrees(_agent()),
        _terminals(handle="term_ok; open /Applications/Calculator.app"),
        observed_at=100.0,
    )[0]
    plan = focus.plan_for_session(session)
    assert plan.method == focus.METHOD_APP
    assert plan.app == "Orca"


def test_orca_focus_uses_the_exact_runtime_handle(monkeypatch):
    monkeypatch.setenv("FREEMICRO_ORCA_COMMAND", "/Applications/Orca.app/orca")
    session = orca.sessions_from_results(
        _worktrees(_agent()), _terminals(), observed_at=100.0
    )[0]
    plan = focus.plan_for_session(session)
    assert plan.method == focus.METHOD_ORCA
    assert plan.command == (
        "/Applications/Orca.app/orca terminal switch --terminal "
        "term_abc-123 --json"
    )
    backend = RecordingBackend()
    assert focus.perform(plan, backend) is True
    assert backend.calls == [("run_shell", (plan.command, None, False))]


def test_cached_orca_sessions_feed_the_existing_stable_slot_resolver():
    provider = orca.OrcaProvider(enabled=True)
    provider.set_active(True)
    orca._publish(  # module-private on purpose: this test owns the cache seam
        orca.sessions_from_results(
            _worktrees(_agent()), _terminals(), observed_at=100.0
        )
    )

    class EmptyStore:
        decay = DEFAULT_DECAY

        @staticmethod
        def sessions():
            return []

    slots = focus.current_slots(
        AgentKeysConfig(), store=EmptyStore(), previous=()
    )
    assert slots[0].path == "/code/orca-project"
    assert slots[0].session is not None
    assert slots[0].session.term_session == "term_abc-123"


def test_layer_two_is_zero_based_index_one_and_releases_other_layers():
    provider = orca.OrcaProvider(enabled=True, layer_index=1)
    request = provider.status_request(force=True)
    assert request == {"m": "device.status", "id": orca.STATUS_REQUEST_ID}

    assert provider.observe_device_message(
        {"id": orca.STATUS_REQUEST_ID, "result": {"layer_index": 1}}
    )
    assert provider.active is True
    assert provider.take_active_change() is True

    assert provider.observe_device_message(
        {"id": orca.STATUS_REQUEST_ID, "result": {"layer_index": 0}}
    )
    assert provider.active is False
    assert provider.take_active_change() is False


def test_unrelated_device_messages_pass_through_to_the_key_bridge():
    provider = orca.OrcaProvider(enabled=True, layer_index=1)
    assert provider.observe_device_message({"m": "v.oai.hid", "p": {}}) is False


def test_provider_polls_both_supported_orca_commands_and_throttles(monkeypatch):
    monkeypatch.setenv("FREEMICRO_ORCA_COMMAND", "orca-test --profile local")
    calls: list[tuple[tuple[str, ...], float]] = []
    now = [10.0]

    def runner(argv: Sequence[str], timeout: float) -> Mapping[str, object]:
        calls.append((tuple(argv), timeout))
        return _worktrees(_agent()) if "worktree" in argv else _terminals()

    provider = orca.OrcaProvider(
        enabled=True,
        layer_index=1,
        runner=runner,
        monotonic=lambda: now[0],
        wall_clock=lambda: 100.0,
    )
    provider.set_active(True)
    assert len(provider.poll()) == 1
    assert provider.poll() == provider.sessions
    assert [call[0] for call in calls] == [
        ("orca-test", "--profile", "local", "worktree", "ps", "--json"),
        ("orca-test", "--profile", "local", "terminal", "list", "--json"),
    ]


def test_provider_failure_clears_state_instead_of_showing_stale_lights():
    def broken(_argv, _timeout):
        raise RuntimeError("runtime unavailable")

    provider = orca.OrcaProvider(enabled=True, runner=broken)
    provider.set_active(True)
    orca._publish(
        orca.sessions_from_results(
            _worktrees(_agent()), _terminals(), observed_at=100.0
        )
    )
    assert provider.poll(force=True) == ()
    assert provider.sessions == ()
    assert provider.error == "runtime unavailable"


def test_config_enables_second_layer_by_default_and_clamps_bad_indices():
    default = orca.OrcaProvider.from_config({}, force_enabled=True)
    assert default.enabled is True
    assert default.layer_index == 1

    high = orca.OrcaProvider.from_config(
        {"integrations": {"orca": {"enabled": True, "layer_index": 99}}}
    )
    assert high.layer_index == 5


def test_orca_focus_command_targets_one_based_agent_key(monkeypatch, capsys):
    session = orca.sessions_from_results(
        _worktrees(_agent()), _terminals(), observed_at=100.0
    )[0]
    slots = [AgentSlot(index=0, path=session.cwd)] + [
        AgentSlot(index=index) for index in range(1, 6)
    ]
    slots[0] = AgentSlot(
        index=0,
        path=session.cwd,
        project=None,
    )

    class Provider:
        error = ""

        def __init__(self, enabled=False):
            self.enabled = enabled

        def set_active(self, _active):
            return True

        def poll(self, force=False):
            return (session,)

    plan = focus.FocusPlan(
        method=focus.METHOD_ORCA,
        command="orca terminal switch --terminal term_abc-123 --json",
        project=session.cwd,
        label="Orca Project",
        session=session,
    )
    monkeypatch.setattr(orca, "OrcaProvider", Provider)
    monkeypatch.setattr("freemicro.agentkeys.resolve_slots", lambda *a, **k: slots)
    monkeypatch.setattr(focus, "plan_for_slot", lambda index, slots: plan)
    monkeypatch.setattr(focus, "perform", lambda selected, backend: selected is plan)
    monkeypatch.setattr("freemicro.input.actions.best_backend", lambda: object())

    args = cli.build_parser().parse_args(["orca-focus", "1"])
    assert args.func(args) == 0
    assert "Orca terminal" in capsys.readouterr().out


def test_importable_profile_keeps_only_chatgpt_on_the_locked_vendor_layer():
    profile_path = (
        Path(__file__).parents[1]
        / "src"
        / "freemicro"
        / "profiles"
        / "ChatGPT-Orca-profile.json"
    )
    document = json.loads(profile_path.read_text(encoding="utf-8"))
    layers = document["profile"]["layers"]
    assert [(layer["id"], layer["name"]) for layer in layers] == [
        (0, "ChatGPT"),
        (1, "Orca"),
        (2, "Future"),
    ]
    chatgpt_codes = [
        key["keycode"] for row in layers[0]["layout"]["base"] for key in row
    ]
    assert all(code.startswith("KV_OAI_") for code in chatgpt_codes)

    orca_codes = [
        key["keycode"] for row in layers[1]["layout"]["base"] for key in row
    ]
    assert orca_codes[:6] == [f"SA_{index}" for index in range(1, 7)]
    assert not any(code.startswith("KV_OAI_") for code in orca_codes)
    assert layers[1]["layout"]["joystick"]["type"] == "RADIAL"
    assert [action["payload"]["cmd"] for action in document["smartActions"]] == [
        f"$HOME/.local/bin/freemicro orca-focus {index}"
        for index in range(1, 7)
    ]
