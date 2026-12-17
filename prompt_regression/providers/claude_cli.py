"""claude-cli provider: one `claude -p` call per case; prompt = system prompt, input on stdin.

The flags are the ones confirmed for CONVENTIONS 5.1 (claude CLI 2.1.299): tools off, no MCP, no
settings files, no CLAUDE.md or plugins, no session file. Each call runs in a fresh empty temp
directory. Every call is counted in the budget file before the process starts; a timeout or an
unreadable reply gets one retry, which is counted too. An error envelope or a binary that cannot
start stops the whole recording (ProviderDown) and is not retried.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from collections.abc import Callable
from typing import Any

from . import Completion, ProviderDown, ProviderError

BASE_ARGS = (
    "-p",
    "--output-format",
    "json",
    "--tools",
    "",
    "--strict-mcp-config",
    "--mcp-config",
    '{"mcpServers":{}}',
    "--restricted",
    "--safe-mode",
    "--disable-slash-commands",
    "--no-session-persistence",
)
PREFLIGHT_SYSTEM = "Reply with the single word: pong"
PREFLIGHT_INPUT = "ping"


def read_envelope(stdout: str, requested_model: str) -> tuple[Completion, bool]:
    """(completion, is_error) from the stdout of a call; ValueError when it is not an envelope."""
    data = json.loads(stdout)
    if not isinstance(data, dict) or not isinstance(data.get("result"), str):
        raise ValueError("no result text")
    is_error = data.get("is_error")
    if not isinstance(is_error, bool):
        raise ValueError("no is_error flag")
    return Completion(data["result"], reported_model(data, requested_model), data), is_error


def reported_model(envelope: dict, requested_model: str) -> str | list[str]:
    """The requested model when `modelUsage` lists it, else its only key, else all keys sorted.

    The CLI can list a helper model next to the one that answered; an empty or missing
    `modelUsage` (a failed call) gives the requested model.
    """
    usage = envelope.get("modelUsage")
    if not isinstance(usage, dict) or not usage:
        return requested_model
    if requested_model in usage:
        return requested_model
    keys = sorted(str(k) for k in usage)
    return keys[0] if len(keys) == 1 else keys


class ClaudeCliProvider:
    name = "claude-cli"

    def __init__(
        self,
        model: str,
        spend: Callable[[str, str], int],
        timeout_s: float = 180,
        executable: str = "claude",
        runner: Callable[..., Any] = subprocess.run,
        workdir_factory: Callable[[], str] = lambda: tempfile.mkdtemp(prefix="prompt-regression-"),
        retries: int = 1,
    ):
        self.model = model
        self.spend = spend  # spend(kind, case_id) -> call number, raises BudgetExceeded
        self.timeout_s = timeout_s
        self.executable = executable
        self.runner = runner
        self.workdir_factory = workdir_factory
        self.retries = retries

    def argv(self, system: str) -> list[str]:
        return [self.executable, *BASE_ARGS, "--model", self.model, "--system-prompt", system]

    def _attempt(self, system: str, user: str, kind: str, case_id: str) -> Completion | None:
        self.spend(kind, case_id)
        try:
            proc = self.runner(
                self.argv(system),
                input=user,
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
                cwd=self.workdir_factory(),
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None
        except OSError as exc:
            raise ProviderDown(f"cannot start {self.executable!r}: {type(exc).__name__}") from exc
        try:
            done, is_error = read_envelope(proc.stdout, self.model)
        except (ValueError, TypeError, RecursionError):
            return None
        if is_error:
            raise ProviderDown("the claude CLI returned an error envelope (is_error is true)")
        return done

    def complete(
        self, prompt: str, case_input: str, case_id: str = "", kind: str = "call"
    ) -> Completion:
        done = self._attempt(prompt, case_input, kind, case_id)
        for _ in range(self.retries):
            if done is not None:
                break
            done = self._attempt(prompt, case_input, "retry", case_id)
        if done is None:
            raise ProviderError(f"no valid reply from the claude CLI for case {case_id!r}")
        return done
