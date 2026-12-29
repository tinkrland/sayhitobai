"""The rail: whatever actually makes the call.

We do not dial. The thing that dials is somebody else's job, and the branch this
is shaped after (`tinkrland/heyphony`, `callheavy`) is where our own client
lives. A rail takes a task and a number and hands back an answer in the same
four state envelope, so the scheduler never learns how the call was made.

Three rails ship here:

* `SimulatedRail` - a scripted centre, in process. This is what the tests and
  the demo run on, and it is the only one that is on by default.
* `HttpRail` - POST the task to a rail you run (heyphony on a box, a queue, a
  person with a phone). It accepts either a finished envelope or a transcript,
  and if it is a transcript we extract against the schema ourselves.
* `NullRail` - refuses, loudly. Chosen when nothing is configured, because a
  silent no is how a coordination service quietly stops coordinating.
"""

from __future__ import annotations

from typing import Protocol

import httpx

from .agent import GoalCallAgent
from .task import envelope


class CallRail(Protocol):
    name: str

    async def run(self, *, item: dict, phone: str, agent: GoalCallAgent) -> dict: ...


class SimulatedRail:
    """A centre that answers from a script. No network, no phone, no cost."""

    name = "simulated"

    def __init__(self, script: list[str] | None = None, *, hang_up: bool = False):
        self.script = list(script or [])
        self.hang_up = hang_up

    async def run(self, *, item: dict, phone: str, agent) -> dict:
        # The agent may be the booking agent or one of the short call agents;
        # both answer opening/respond and both report closing, so this stays the
        # same for a two minute negotiation and a twenty second check.
        await agent.opening()
        if self.hang_up:
            agent.transcript.append({"speaker": "other", "text": "(line went dead)"})
            agent.finished_reason = "no_answer"
            return envelope(
                result=None,
                schema=item["must_collect"],
                transcript=agent.transcript,
                outcome="no_answer",
            )
        for line in self.script:
            if getattr(agent, "closing", False):
                break
            await agent.respond(line)
            if getattr(agent, "closing", False):
                break
        if not getattr(agent, "closing", False):
            agent.finished_reason = agent.finished_reason or "completed"
        finalised = agent.finalize()
        return await finalised if hasattr(finalised, "__await__") else finalised


class HttpRail:
    """A rail we run somewhere else. heyphony's callheavy fits here as-is."""

    name = "http"

    def __init__(self, url: str, token: str = "", timeout: float = 600.0):
        self.url = url
        self.token = token
        self.timeout = timeout

    async def run(self, *, item: dict, phone: str, agent: GoalCallAgent) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        payload = {
            "to": phone,
            "goal": item["goal"],
            "must_collect": item["must_collect"],
            "success": item["success"],
            "notes": item.get("notes") or "",
            "language": (item.get("language") or {}).get("locale")
            if isinstance(item.get("language"), dict)
            else item.get("language"),
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(self.url, json=payload, headers=headers)
            response.raise_for_status()
            body = response.json()

        # Either the rail already answered in the envelope, or it sent back what
        # was said and we extract here.
        if isinstance(body, dict) and "result_status" in body:
            return body
        transcript = body.get("transcript") if isinstance(body, dict) else None
        if transcript is None:
            transcript = body if isinstance(body, list) else []
        return await agent.extract_from_transcript(transcript)


class NullRail:
    name = "none"

    async def run(self, *, item: dict, phone: str, agent: GoalCallAgent) -> dict:
        return envelope(
            result=None,
            schema=item["must_collect"],
            transcript=[],
            error={"code": "provider_unavailable", "message": "no call rail is configured"},
        )


def build_rail(settings) -> CallRail:
    url = getattr(settings, "rail_url", "") or ""
    if url:
        return HttpRail(url, getattr(settings, "rail_token", "") or "")
    return NullRail()
