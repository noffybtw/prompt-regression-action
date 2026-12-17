"""Model providers used by `prompt-regression record`: a deterministic fake and the claude CLI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class ProviderError(Exception):
    """One call failed in a way that may be worth a retry (timeout, unreadable output)."""


class ProviderDown(Exception):
    """The provider cannot work (error envelope, binary missing): stop the whole recording."""


@dataclass(frozen=True)
class Completion:
    output: str
    # the model that answered; the requested one when the provider does not say, a sorted list
    # of names when it lists several and none is the requested one
    model: str | list[str]
    envelope: dict[str, Any] | None = None
