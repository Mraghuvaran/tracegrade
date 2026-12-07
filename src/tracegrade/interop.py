"""Interop: import trajectories from agent observability formats.

Tracegrade should not force you to re-run an agent just to evaluate it.
These adapters turn recorded traces into :class:`~tracegrade.models.Trajectory`
objects:

- **OpenTelemetry GenAI spans** (OTLP JSON export or a flat span list)
- **LangSmith runs** (exported run JSON, including nested child runs)

Example::

    import json
    from tracegrade import trajectory_from_otel, trajectory_from_langsmith

    trajectory = trajectory_from_otel(json.load(open("otlp-trace.json")))
    trajectory = trajectory_from_langsmith(json.load(open("langsmith-run.json")))

Unrecognized payload shapes raise ``ValueError`` rather than guessing.
"""

from __future__ import annotations

import json
from typing import Any

from .models import ToolCall, Trajectory


def _text(value: Any) -> str:
    """Flatten the many shapes message content takes in exports."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = [_text(item) for item in value]
        return "\n".join(part for part in parts if part)
    if isinstance(value, dict):
        for key in ("content", "text", "message", "body", "output", "outputs"):
            if key in value:
                return _text(value[key])
        return json.dumps(value, ensure_ascii=False, default=str)
    return str(value)


def _json_arguments(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {"raw": value}
        return parsed if isinstance(parsed, dict) else {"raw": value}
    return {}


# --------------------------------------------------------------------------- #
# OpenTelemetry
# --------------------------------------------------------------------------- #


def _otel_attributes(attributes: Any) -> dict[str, Any]:
    """Accept OTLP ``[{"key", "value": {"stringValue"}}]`` or a plain mapping."""
    if isinstance(attributes, dict):
        return attributes
    result: dict[str, Any] = {}
    for item in attributes or []:
        if not isinstance(item, dict) or "key" not in item:
            continue
        value = item.get("value")
        if isinstance(value, dict):
            for key in ("stringValue", "intValue", "doubleValue", "boolValue"):
                if key in value:
                    value = value[key]
                    break
            else:
                if "arrayValue" in value:
                    value = value["arrayValue"].get("values", [])
                else:
                    value = json.dumps(value, default=str)
        result[str(item["key"])] = value
    return result


def _flatten_otel(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [span for span in payload if isinstance(span, dict)]
    if not isinstance(payload, dict):
        raise ValueError("OTel payload must be a span list or an OTLP JSON object")
    if "resourceSpans" in payload:
        spans: list[dict[str, Any]] = []
        for resource in payload.get("resourceSpans") or []:
            for scope in resource.get("scopeSpans") or resource.get("instrumentationLibrarySpans") or []:
                spans.extend(scope.get("spans") or [])
        return spans
    if "spans" in payload:
        return list(payload["spans"])
    if "name" in payload:  # a single span
        return [payload]
    raise ValueError("could not find spans in OTel payload")


def _otel_start(span: dict[str, Any]) -> int:
    value = span.get("startTimeUnixNano", span.get("start_time_unix_nano", 0))
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def trajectory_from_otel(payload: Any) -> Trajectory:
    """Convert OTel GenAI spans (OTLP JSON or a flat list) into a trajectory."""
    spans = sorted(_flatten_otel(payload), key=_otel_start)
    trajectory = Trajectory(metadata={"source": "otel", "spans": len(spans)})
    usage: dict[str, int] = {}
    trace_id = ""

    for span in spans:
        attrs = _otel_attributes(span.get("attributes"))
        trace_id = trace_id or str(span.get("traceId", span.get("trace_id", "")))
        operation = str(attrs.get("gen_ai.operation.name", "")) or str(span.get("name", ""))
        model = attrs.get("gen_ai.request.model")

        for key, target in (
            ("gen_ai.usage.input_tokens", "input_tokens"),
            ("gen_ai.usage.output_tokens", "output_tokens"),
        ):
            if attrs.get(key) is not None:
                try:
                    usage[target] = usage.get(target, 0) + int(attrs[key])
                except (TypeError, ValueError):
                    pass

        status = span.get("status") or {}
        if status.get("code") in ("ERROR", "STATUS_CODE_ERROR", 2):
            trajectory.error = str(status.get("message") or "otel span reported an error")

        output_text = _text(
            attrs.get("gen_ai.output.messages")
            or attrs.get("gen_ai.completion")
            or attrs.get("gen_ai.tool.call.result")
        )
        tool_name = str(attrs.get("gen_ai.tool.name", ""))
        is_tool = "tool" in operation.lower() or operation.lower().startswith("execute_tool")

        if is_tool:
            trajectory.add_step(
                role="tool",
                content=output_text,
                metadata={
                    "tool_name": tool_name or str(span.get("name", "")),
                    "tool_call_id": str(attrs.get("gen_ai.tool.call.id", "")),
                },
            )
            continue

        tool_calls: list[ToolCall] = []
        for message in _as_message_list(attrs.get("gen_ai.output.messages")):
            for call in message.get("tool_calls") or []:
                function = call.get("function", call) if isinstance(call, dict) else {}
                tool_calls.append(
                    ToolCall(
                        name=str(function.get("name", "")),
                        arguments=_json_arguments(function.get("arguments")),
                        id=str(call.get("id", "")) if isinstance(call, dict) else "",
                    )
                )

        if output_text or tool_calls:
            metadata: dict[str, Any] = {}
            if model:
                metadata["model"] = model
            trajectory.add_step(
                role="assistant", content=output_text, tool_calls=tool_calls, metadata=metadata
            )

    if trace_id:
        trajectory.metadata["trace_id"] = trace_id
    if usage:
        trajectory.usage = usage
    assistant_turns = [step.content for step in trajectory.steps if step.role == "assistant"]
    trajectory.final_answer = assistant_turns[-1] if assistant_turns else ""
    return trajectory


def _as_message_list(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


# --------------------------------------------------------------------------- #
# LangSmith
# --------------------------------------------------------------------------- #


def _langsmith_usage(run: dict[str, Any], usage: dict[str, int]) -> None:
    outputs = run.get("outputs")
    extra = run.get("extra")
    sources: list[dict[str, Any]] = []
    if isinstance(outputs, dict):
        sources.append(outputs)
    if isinstance(extra, dict):
        if isinstance(extra.get("metadata"), dict):
            sources.append(extra["metadata"])
        sources.append(extra)
    for source in sources:
        for key, target in (
            ("input_tokens", "input_tokens"),
            ("output_tokens", "output_tokens"),
            ("total_tokens", "total_tokens"),
            ("prompt_tokens", "input_tokens"),
            ("completion_tokens", "output_tokens"),
        ):
            if source.get(key) is not None:
                try:
                    usage[target] = usage.get(target, 0) + int(source[key])
                except (TypeError, ValueError):
                    pass


def _langsmith_tool_calls(outputs: Any) -> list[ToolCall]:
    messages = outputs if isinstance(outputs, list) else [outputs]
    calls: list[ToolCall] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        for call in message.get("tool_calls") or []:
            if not isinstance(call, dict):
                continue
            calls.append(
                ToolCall(
                    name=str(call.get("name", "")),
                    arguments=_json_arguments(call.get("args", call.get("arguments"))),
                    id=str(call.get("id", "")),
                )
            )
    return calls


def trajectory_from_langsmith(run: dict[str, Any]) -> Trajectory:
    """Convert a LangSmith run tree (exported JSON) into a trajectory."""
    if not isinstance(run, dict) or "run_type" not in run and "child_runs" not in run:
        raise ValueError("payload does not look like a LangSmith run")

    trajectory = Trajectory(metadata={"source": "langsmith"})
    usage: dict[str, int] = {}

    def visit(node: dict[str, Any]) -> None:
        run_type = str(node.get("run_type", ""))
        name = str(node.get("name", ""))
        if node.get("error"):
            trajectory.error = str(node["error"])
        _langsmith_usage(node, usage)

        if run_type == "llm":
            output_text = _text(node.get("outputs"))
            calls = _langsmith_tool_calls(node.get("outputs"))
            if output_text or calls:
                trajectory.add_step(
                    role="assistant",
                    content=output_text,
                    tool_calls=calls,
                    metadata={"name": name} if name else {},
                )
        elif run_type == "tool":
            trajectory.add_step(
                role="tool",
                content=_text(node.get("outputs")),
                metadata={"tool_name": name, "arguments": _json_arguments(node.get("inputs"))},
            )
        for child in node.get("child_runs") or []:
            if isinstance(child, dict):
                visit(child)

    visit(run)
    if usage:
        trajectory.usage = usage
    if run.get("id"):
        trajectory.metadata["run_id"] = str(run["id"])
    assistant_turns = [step.content for step in trajectory.steps if step.role == "assistant"]
    trajectory.final_answer = assistant_turns[-1] if assistant_turns else ""
    return trajectory


def steps_summary(trajectory: Trajectory) -> str:
    """One-line human summary of an imported trajectory."""
    return " -> ".join(f"{step.role}:{step.content[:40]!r}" for step in trajectory.steps)


__all__ = [
    "trajectory_from_langsmith",
    "trajectory_from_otel",
]
