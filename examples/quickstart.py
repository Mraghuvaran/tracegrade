"""Tracegrade quickstart: a toy agent, three tasks, one run.

Run from the repository root:

    python examples/quickstart.py
"""

from tracegrade import Task, ToolCall, Trajectory, run_suite
from tracegrade.report import print_run
from tracegrade.storage import save_run


def my_agent(task: Task) -> Trajectory:
    """A tiny rule-based agent so this example needs no API key."""
    trajectory = Trajectory()
    prompt = task.prompt.lower()

    if "weather" in prompt:
        trajectory.add_step(
            role="assistant",
            content="Checking the weather.",
            tool_calls=[ToolCall(name="get_weather", arguments={"city": "Paris"})],
        )
        trajectory.add_step(role="tool", content="Sunny, 21C in Paris.")

    if "capital of france" in prompt:
        answer = "The capital of France is Paris."
    elif "weather" in prompt:
        answer = "It is sunny and 21C in Paris."
    elif "json" in prompt:
        answer = '{"city": "Paris", "country": "France"}'
    else:
        answer = f"Echo: {task.prompt}"

    trajectory.add_step(role="assistant", content=answer)
    trajectory.final_answer = answer
    return trajectory


# Graders are declared per task as JSON-friendly specs. You can also construct
# grader objects in Python and pass them as the third argument to run_suite(),
# in which case they apply to every task that does not declare its own.
tasks = [
    Task(
        id="capital-france",
        input="What is the capital of France?",
        graders=[{"type": "contains", "needles": ["Paris"]}],
    ),
    Task(
        id="weather-tool",
        input="Check the weather in Paris and summarize it.",
        tools=["get_weather"],
        graders=[
            {"type": "tool_sequence", "expected": ["get_weather"], "mode": "subset"},
            {"type": "max_steps", "max_steps": 3},
        ],
    ),
    Task(
        id="json-extract",
        input="Return the city and country as JSON: Paris, France.",
        graders=[
            {"type": "json_valid"},
            {"type": "json", "expected": {"city": "Paris", "country": "France"}},
        ],
    ),
]

run = run_suite(
    tasks,
    my_agent,
    suite_name="quickstart",
    agent_name="quickstart:my_agent",
    trials=2,
    metadata={"model": "rule-based", "scaffold": "quickstart"},
)

print_run(run)
print(f"\npass@k={run.pass_at_k:.2f}  pass^k={run.pass_hat_k:.2f}  CI={run.pass_rate_ci}")
print(f"Saved to {save_run(run)}")
