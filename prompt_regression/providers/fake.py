"""Deterministic fake provider: keyword triage of a support message, in the format asked for.

It simulates a model that follows the prompt's output instruction: when the prompt text mentions
JSON the answer is one JSON object, otherwise it is a plain sentence. The answer depends only on
(prompt, input), never on time or a random source, so recordings made with it are reproducible.
It is a stand-in for offline tests and the committed demo, not a measurement of any model.
"""

from __future__ import annotations

import json

from . import Completion

CATEGORIES = (
    ("billing", ("charge", "charged", "invoice", "refund", "payment", "bill", "price")),
    ("shipping", ("deliver", "shipping", "package", "parcel", "tracking", "arrive")),
    ("account", ("password", "login", "log in", "account", "e-mail address", "sign in")),
)
HIGH = ("urgent", "immediately", "twice", "again", "fraud", "locked", "asap", "wrong")
LOW = ("when you can", "no rush", "just wondering", "curious", "question about")


def triage(text: str) -> tuple[str, str]:
    low = text.lower()
    category = next((name for name, words in CATEGORIES if any(w in low for w in words)), "other")
    if any(w in low for w in HIGH):
        urgency = "high"
    elif any(w in low for w in LOW):
        urgency = "low"
    else:
        urgency = "normal"
    return category, urgency


def summary_of(text: str) -> str:
    one_line = " ".join(text.split())
    return one_line if len(one_line) <= 100 else one_line[:97] + "..."


class FakeProvider:
    name = "fake"

    def __init__(self, model: str):
        self.model = model

    def complete(self, prompt: str, case_input: str, case_id: str = "") -> Completion:
        category, urgency = triage(case_input)
        summary = summary_of(case_input)
        if "json" in prompt.lower():
            reply = json.dumps({"category": category, "urgency": urgency, "summary": summary})
        else:
            reply = (
                f"This message is about {category} and looks {urgency} priority. "
                f"The customer wrote: {summary} Please have a look when possible."
            )
        return Completion(reply, self.model)
