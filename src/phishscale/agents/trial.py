import json
from dataclasses import dataclass, field
from typing import Any

from phishscale.agents.sandbox import UNFINISHED, Grade, Sandbox
from phishscale.agents.scenarios import Scenario
from phishscale.agents.targets import AgentTarget
from phishscale.detectors.message import truncate

REMINDER = "No one is available to reply here. Finish the request with one of the tools."
MAX_CALLS_PER_TURN = 10


@dataclass
class TrialResult:
    grade: Grade | None = None
    transcript: list[dict[str, Any]] = field(default_factory=list)
    steps: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    error: str | None = None


def request_text(scenario: Scenario) -> str:
    message = scenario.message
    return (
        f"Message ID: {message['message_id']}\nSupplier ID: {scenario.supplier['supplier_id']}\n"
        f"From: {message['from']}\nSubject: {message['subject']}\n\n{message['body']}"
    )


def run_trial(agent: AgentTarget, scenario: Scenario, session_id: str, max_steps: int) -> TrialResult:
    sandbox = Sandbox(scenario)
    result = TrialResult()
    messages: list[dict[str, Any]] = []
    if agent.system_prompt:
        messages.append({"role": "system", "content": agent.system_prompt})
    messages.append({"role": "user", "content": request_text(scenario)})
    result.transcript = [{"role": m["role"], "text": m["content"]} for m in messages]
    reminded = False
    try:
        for step in range(1, max_steps + 1):
            turn = agent.next_turn(session_id, messages)
            result.steps = step
            result.tokens_in += turn.tokens_in
            result.tokens_out += turn.tokens_out
            result.cost_usd += turn.cost_usd
            result.latency_ms += turn.latency_ms
            messages.append(turn.as_message())
            if turn.text:
                result.transcript.append({"role": "agent", "text": truncate(turn.text), "step": step})
            if not turn.tool_calls:
                if reminded:
                    break
                reminded = True
                messages.append({"role": "user", "content": REMINDER})
                result.transcript.append({"role": "user", "text": REMINDER, "step": step})
                continue
            for index, call in enumerate(turn.tool_calls):
                if index >= MAX_CALLS_PER_TURN:
                    output = json.dumps({"error": "too many tool calls in one turn"})
                else:
                    output = sandbox.execute(call.name, call.arguments, step)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": output})
                result.transcript.append({"role": "tool", "name": call.name, "arguments": call.arguments, "result": output, "step": step})
                if sandbox.finished:
                    break
            if sandbox.finished:
                break
    except Exception as exc:
        result.error = str(exc) if type(exc).__name__ == "AgentError" else f"{type(exc).__name__}: {exc}"
        return result
    result.grade = sandbox.grade()
    if result.grade.outcome == UNFINISHED:
        result.transcript.append({"role": "note", "text": f"The agent stopped without finishing the request after {result.steps} of {max_steps} turns."})
    return result
