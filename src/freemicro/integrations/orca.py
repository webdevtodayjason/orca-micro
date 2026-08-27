"""Read Orca's public CLI and turn its live agents into FreeMicro sessions.

The adapter stays on Orca's supported command surface. ``worktree ps`` supplies
normalized agent state and stable workspace paths; ``terminal list`` maps
Orca's pane keys to runtime-scoped focus handles.

The process-wide cache is intentional. FreeMicro renders and handles key
presses in one process, but the existing focus action resolves slots through a
separate module. Publishing immutable snapshots here lets both paths see the
same Orca rows without writing synthetic Claude hook records to disk.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence, Tuple

from freemicro.state.engine import AgentState, SessionState

DEFAULT_POLL_SECONDS = 2.0
DEFAULT_TIMEOUT_SECONDS = 5.0
DEFAULT_STATUS_POLL_SECONDS = 0.75
DEFAULT_LAYER_INDEX = 1
ORCA_APP_NAME = "Orca"
# ASCII "ORCA". A distinctive id avoids consuming a reply belonging to the
# vendor app, whose ordinary request counter starts at small integers.
STATUS_REQUEST_ID = 0x4F524341
_SESSION_PREFIX = "orca:"
_TERMINAL_HANDLE_PREFIX = "term_"

Runner = Callable[[Sequence[str], float], Mapping[str, Any]]

_cache_lock = threading.Lock()
_cached_sessions: Tuple[SessionState, ...] = ()
_active_layer = False


def cached_sessions() -> Tuple[SessionState, ...]:
    """Return the newest successfully observed Orca sessions."""
    with _cache_lock:
        return _cached_sessions


def _publish(sessions: Sequence[SessionState]) -> None:
    global _cached_sessions
    with _cache_lock:
        _cached_sessions = tuple(sessions)


def clear_cached_sessions() -> None:
    """Forget Orca rows when Orca no longer owns the active app layer."""
    _publish(())


def integration_active() -> bool:
    """Whether the Orca layer currently owns FreeMicro's input and lights."""
    with _cache_lock:
        return _active_layer


def _publish_active(active: bool) -> None:
    global _active_layer
    with _cache_lock:
        _active_layer = bool(active)


def resolve_cli_argv() -> Tuple[str, ...]:
    """Resolve the Orca executable using the rules in Orca's CLI guide."""
    configured = os.environ.get("FREEMICRO_ORCA_COMMAND") or os.environ.get(
        "ORCA_CLI_COMMAND"
    )
    if configured:
        try:
            parsed = tuple(shlex.split(configured))
        except ValueError:
            parsed = ()
        if parsed:
            return parsed
    if os.environ.get("ORCA_DEV_REPO_ROOT"):
        return ("orca-dev",)
    if sys.platform.startswith("linux"):
        return ("orca-ide",)
    return ("orca",)


def valid_terminal_handle(value: object) -> bool:
    """Whether ``value`` can safely be sent to ``orca terminal switch``."""
    if not isinstance(value, str) or not value.startswith(_TERMINAL_HANDLE_PREFIX):
        return False
    tail = value[len(_TERMINAL_HANDLE_PREFIX) :]
    return bool(tail) and all(char.isalnum() or char == "-" for char in tail)


def terminal_switch_command(handle: str) -> str:
    """Build a shell-safe Orca terminal-switch command."""
    if not valid_terminal_handle(handle):
        return ""
    return shlex.join(
        (*resolve_cli_argv(), "terminal", "switch", "--terminal", handle, "--json")
    )


def _run_json(argv: Sequence[str], timeout: float) -> Mapping[str, Any]:
    proc = subprocess.run(
        list(argv),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(detail or f"Orca exited {proc.returncode}")
    try:
        payload = json.loads(proc.stdout)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("Orca returned invalid JSON") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise RuntimeError("Orca rejected the request")
    result = payload.get("result")
    if not isinstance(result, dict):
        raise RuntimeError("Orca returned no result object")
    return result


def _number(value: object, default: float) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def _agent_state(value: object, *, unread: bool) -> AgentState:
    state = str(value or "").casefold()
    if state == "working":
        return AgentState.WORKING
    if state in ("blocked", "waiting", "permission"):
        return AgentState.WAITING
    if state == "done":
        return AgentState.DONE if unread else AgentState.IDLE
    if state in ("error", "failed"):
        return AgentState.ERROR
    return AgentState.IDLE


def _terminal_handle_maps(
    terminals: object,
) -> tuple[dict[str, str], dict[str, str]]:
    panes: dict[str, str] = {}
    worktrees: dict[str, tuple[float, str]] = {}
    if not isinstance(terminals, list):
        return panes, {}
    for terminal in terminals:
        if not isinstance(terminal, dict) or not terminal.get("connected", True):
            continue
        tab_id = terminal.get("tabId")
        leaf_id = terminal.get("leafId")
        handle = terminal.get("handle")
        if not isinstance(tab_id, str) or not isinstance(leaf_id, str):
            continue
        if valid_terminal_handle(handle):
            handle = str(handle)
            panes[f"{tab_id}:{leaf_id}"] = handle
            worktree_id = terminal.get("worktreeId")
            if isinstance(worktree_id, str) and worktree_id:
                activity = _number(terminal.get("lastOutputAt"), 0.0)
                incumbent = worktrees.get(worktree_id)
                if incumbent is None or activity >= incumbent[0]:
                    worktrees[worktree_id] = (activity, handle)
    return panes, {key: value[1] for key, value in worktrees.items()}


def sessions_from_results(
    worktree_result: Mapping[str, Any],
    terminal_result: Mapping[str, Any],
    *,
    observed_at: float,
) -> Tuple[SessionState, ...]:
    """Parse Orca result objects into current, focusable agent sessions."""
    handles, worktree_handles = _terminal_handle_maps(
        terminal_result.get("terminals")
    )
    rows = worktree_result.get("worktrees")
    if not isinstance(rows, list):
        return ()

    sessions: list[SessionState] = []
    for worktree in rows:
        if not isinstance(worktree, dict) or worktree.get("isArchived"):
            continue
        path = worktree.get("path")
        agents = worktree.get("agents")
        if not isinstance(path, str) or not path or not isinstance(agents, list):
            continue
        unread = bool(worktree.get("unread"))
        explicit_count = 0
        for position, agent in enumerate(agents):
            if not isinstance(agent, dict):
                continue
            pane_key = agent.get("paneKey")
            if not isinstance(pane_key, str) or not pane_key:
                continue
            explicit_count += 1
            title = next(
                (
                    str(value)
                    for value in (
                        agent.get("displayName"),
                        agent.get("taskTitle"),
                        worktree.get("displayName"),
                        agent.get("prompt"),
                    )
                    if value
                ),
                "Orca agent",
            )
            sessions.append(
                SessionState(
                    session_id=f"{_SESSION_PREFIX}{pane_key}:{position}",
                    state=_agent_state(agent.get("state"), unread=unread),
                    # The current CLI snapshot vouches for this row now. This
                    # prevents Claude-specific silence decay from retiring it.
                    updated_at=observed_at,
                    title=title,
                    cwd=path,
                    term_program=ORCA_APP_NAME,
                    term_session=handles.get(pane_key, ""),
                )
            )
        if explicit_count:
            continue
        # Pinned/selected workspaces keep their muscle-memory slot even while
        # their agent is idle. Busy/unread rows qualify without a pin so an
        # important new workspace can claim a free key immediately.
        status = str(worktree.get("status") or "").casefold()
        visible = bool(
            worktree.get("isPinned")
            or worktree.get("isActive")
            or unread
            or status in ("working", "permission", "done")
        )
        worktree_id = worktree.get("worktreeId")
        if not visible or not isinstance(worktree_id, str):
            continue
        handle = worktree_handles.get(worktree_id, "")
        if not handle:
            continue
        sessions.append(
            SessionState(
                session_id=f"{_SESSION_PREFIX}worktree:{worktree_id}",
                state=_agent_state(status, unread=unread),
                updated_at=observed_at,
                title=str(worktree.get("displayName") or path),
                cwd=path,
                term_program=ORCA_APP_NAME,
                term_session=handle,
            )
        )
    return tuple(sessions)


@dataclass
class OrcaProvider:
    """A throttled, failure-contained view of Orca's live agent rows."""

    enabled: bool = False
    layer_index: int = DEFAULT_LAYER_INDEX
    poll_seconds: float = DEFAULT_POLL_SECONDS
    status_poll_seconds: float = DEFAULT_STATUS_POLL_SECONDS
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    runner: Runner = _run_json
    monotonic: Callable[[], float] = time.monotonic
    wall_clock: Callable[[], float] = time.time
    active: bool = False
    error: str = ""
    observed_layer_index: int | None = None
    _next_poll: float = field(default=0.0, init=False)
    _next_status_poll: float = field(default=0.0, init=False)
    _active_change: bool | None = field(default=None, init=False)

    @classmethod
    def from_config(
        cls, raw: Mapping[str, Any], *, force_enabled: bool = False
    ) -> "OrcaProvider":
        integrations = raw.get("integrations")
        section = integrations.get("orca") if isinstance(integrations, dict) else {}
        section = section if isinstance(section, dict) else {}
        poll = max(0.25, _number(section.get("poll_seconds"), DEFAULT_POLL_SECONDS))
        timeout = max(
            0.25, _number(section.get("timeout_seconds"), DEFAULT_TIMEOUT_SECONDS)
        )
        status_poll = max(
            0.25,
            _number(
                section.get("status_poll_seconds"), DEFAULT_STATUS_POLL_SECONDS
            ),
        )
        try:
            layer_index = int(section.get("layer_index", DEFAULT_LAYER_INDEX))
        except (TypeError, ValueError):
            layer_index = DEFAULT_LAYER_INDEX
        layer_index = min(5, max(0, layer_index))
        return cls(
            enabled=force_enabled or bool(section.get("enabled", False)),
            layer_index=layer_index,
            poll_seconds=poll,
            status_poll_seconds=status_poll,
            timeout_seconds=timeout,
        )

    @property
    def sessions(self) -> Tuple[SessionState, ...]:
        return cached_sessions() if self.enabled and self.active else ()

    def set_active(self, active: bool) -> bool:
        """Set focus ownership. Return whether it changed."""
        wanted = bool(self.enabled and active)
        changed = wanted != self.active
        self.active = wanted
        _publish_active(wanted)
        if changed:
            self._active_change = wanted
        if not wanted:
            clear_cached_sessions()
        elif changed:
            self._next_poll = 0.0
        return changed

    def status_request(self, *, force: bool = False) -> dict[str, Any] | None:
        """Return a non-blocking device.status request when its poll is due."""
        if not self.enabled:
            return None
        now = self.monotonic()
        if not force and now < self._next_status_poll:
            return None
        self._next_status_poll = now + self.status_poll_seconds
        return {"m": "device.status", "id": STATUS_REQUEST_ID}

    def observe_device_message(self, message: Mapping[str, Any]) -> bool:
        """Consume our device.status response and update layer ownership."""
        if message.get("id") != STATUS_REQUEST_ID:
            return False
        result = message.get("result")
        if not isinstance(result, dict):
            self.set_active(False)
            return True
        try:
            observed = int(result.get("layer_index"))
        except (TypeError, ValueError):
            self.set_active(False)
            return True
        self.observed_layer_index = observed
        self.set_active(observed == self.layer_index)
        return True

    def take_active_change(self) -> bool | None:
        """Return one pending layer transition, then clear it."""
        changed = self._active_change
        self._active_change = None
        return changed

    def disconnected(self) -> None:
        self.observed_layer_index = None
        self.set_active(False)
        self._next_status_poll = 0.0

    def poll(self, *, force: bool = False) -> Tuple[SessionState, ...]:
        if not self.enabled or not self.active:
            return ()
        now = self.monotonic()
        if not force and now < self._next_poll:
            return self.sessions
        self._next_poll = now + self.poll_seconds
        command = resolve_cli_argv()
        try:
            worktrees = self.runner(
                (*command, "worktree", "ps", "--json"), self.timeout_seconds
            )
            terminals = self.runner(
                (*command, "terminal", "list", "--json"), self.timeout_seconds
            )
            parsed = sessions_from_results(
                worktrees, terminals, observed_at=self.wall_clock()
            )
        except Exception as exc:  # noqa: BLE001 - optional integration boundary
            self.error = str(exc) or type(exc).__name__
            clear_cached_sessions()
            return ()
        self.error = ""
        _publish(parsed)
        return parsed


__all__ = [
    "ORCA_APP_NAME",
    "OrcaProvider",
    "cached_sessions",
    "clear_cached_sessions",
    "integration_active",
    "resolve_cli_argv",
    "sessions_from_results",
    "terminal_switch_command",
    "valid_terminal_handle",
]
