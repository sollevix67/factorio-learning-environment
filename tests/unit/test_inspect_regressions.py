import asyncio
import socket
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from inspect_ai.scorer import Target

from fle.eval.inspect.integration import scorers, simple_server_pool
from fle.eval.inspect.integration.solver import should_record_intermediate_score
from fle.eval.inspect.sandbox import sandbox_solver


@pytest.mark.parametrize("explicit_endpoint", [False, True])
def test_server_pool_waits_for_the_only_server(monkeypatch, explicit_endpoint):
    monkeypatch.delenv("FACTORIO_SERVER_ADDRESS", raising=False)
    monkeypatch.delenv("FACTORIO_SERVER_PORT", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEYS", raising=False)
    monkeypatch.setenv("PORT_OFFSET", "0")
    discover = Mock(return_value=(["127.0.0.1"], [34197], [27000]))
    monkeypatch.setattr(simple_server_pool, "get_local_container_ips", discover)
    if explicit_endpoint:
        monkeypatch.setenv("FACTORIO_SERVER_ADDRESS", "127.0.0.1")
        monkeypatch.setenv("FACTORIO_SERVER_PORT", "27000")

    async def run():
        pool = simple_server_pool.SimpleServerPool(max_servers=32)
        assert (await pool.get_server_allocation()).run_idx == 0
        pending = asyncio.create_task(pool.get_server_allocation())
        await asyncio.sleep(0)
        assert not pending.done()

        await pool.release_run_idx(0)
        await pool.release_run_idx(0)
        assert (await asyncio.wait_for(pending, timeout=1)).run_idx == 0
        assert pool.get_available_count() == 0
        await pool.release_run_idx(0)

    asyncio.run(run())
    assert discover.call_count == (0 if explicit_endpoint else 1)


@pytest.mark.parametrize(
    "solver_factory, task_key",
    [
        (sandbox_solver.factorio_sandbox_controlled_solver, "iron_plate_throughput"),
        (sandbox_solver.factorio_sandbox_unbounded_solver, "open_play_production"),
    ],
)
def test_sandbox_solver_reports_bridge_failures(monkeypatch, solver_factory, task_key):
    monkeypatch.setattr(sandbox_solver, "_wait_for_bridge", AsyncMock())
    bridge_exec = AsyncMock(side_effect=RuntimeError("bridge disconnected"))
    monkeypatch.setattr(sandbox_solver, "_bridge_exec", bridge_exec)
    state = SimpleNamespace(metadata={"env_id": task_key})

    with pytest.raises(RuntimeError, match="bridge disconnected"):
        asyncio.run(solver_factory()(state))

    bridge_exec.assert_awaited_once_with("reset", {"task_key": task_key})
    assert not hasattr(state, "output")


def test_sandbox_controlled_scores_measured_throughput(monkeypatch):
    task_key = "iron_plate_throughput"
    responses = {
        "reset": {"task_key": task_key},
        "system-prompt": {"system_prompt": "System prompt"},
        "observe": {},
        "execute": {"score": 8, "production_score": 1000, "reward": 8},
    }
    trajectory = SimpleNamespace()
    monkeypatch.delenv("FLE_VISION", raising=False)
    monkeypatch.setattr(sandbox_solver, "_wait_for_bridge", AsyncMock())
    monkeypatch.setattr(
        sandbox_solver,
        "_bridge_exec",
        AsyncMock(side_effect=lambda cmd, *a, **kw: responses[cmd]),
    )
    monkeypatch.setattr(sandbox_solver.Observation, "from_dict", lambda _: object())
    formatter = Mock()
    formatter.format.return_value = SimpleNamespace(raw_str="Observation")
    monkeypatch.setattr(
        sandbox_solver, "TreeObservationFormatter", Mock(return_value=formatter)
    )
    output = sandbox_solver.ModelOutput.from_content("mock", "```python\npass\n```")
    monkeypatch.setattr(
        sandbox_solver,
        "get_model",
        lambda: SimpleNamespace(generate=AsyncMock(return_value=output)),
    )
    monkeypatch.setattr(sandbox_solver, "store_as", lambda _: trajectory)
    monkeypatch.setattr(scorers, "apply_intermediate_scoring", AsyncMock())
    state = SimpleNamespace(
        metadata={"env_id": task_key, "trajectory_length": 1}, messages=[]
    )

    asyncio.run(sandbox_solver.factorio_sandbox_controlled_solver()(state))

    assert trajectory.final_score == 8
    assert trajectory.scores == [8]


def test_bridge_reset_switches_task(monkeypatch):
    if not hasattr(socket, "AF_UNIX"):
        monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    from fle.eval.inspect.sandbox import bridge_service

    previous_task = SimpleNamespace(task_key="iron_ore_throughput")
    target_task = bridge_service._create_task("iron_plate_throughput")
    monkeypatch.setattr(target_task, "setup", Mock())
    env = SimpleNamespace(task=previous_task, reset=Mock())
    instance = object()
    monkeypatch.setattr(bridge_service, "_gym_env", env)
    monkeypatch.setattr(bridge_service, "_instance", instance)
    monkeypatch.setattr(bridge_service, "_create_task", Mock(return_value=target_task))
    handler = SimpleNamespace(
        _read_body=lambda: {"task_key": "iron_plate_throughput"},
        _send_json=Mock(),
    )

    bridge_service.BridgeHandler._handle_reset(handler)

    bridge_service._create_task.assert_called_once_with("iron_plate_throughput")
    target_task.setup.assert_called_once_with(instance)
    assert env.task is target_task
    env.reset.assert_called_once_with(options={"game_state": None})
    handler._send_json.assert_called_once_with(
        {"status": "ok", "task_key": "iron_plate_throughput"}
    )


@pytest.mark.parametrize(
    "production, success, proportion", [(8, False, 0.5), (16, True, 1.0)]
)
def test_throughput_score_separates_success_and_progress(
    monkeypatch, production, success, proportion
):
    trajectory = SimpleNamespace(
        final_score=production,
        production_score=production,
        scores=[production],
        error=None,
        total_steps=1,
    )
    monkeypatch.setattr(scorers, "store_as", lambda _: trajectory)
    state = SimpleNamespace(metadata={"expected_production_score": 16})

    result = asyncio.run(scorers.comprehensive_factorio_scorer()(state, Target("16")))

    assert result.value == {
        "quota_achieved": success,
        "throughput_proportion": proportion,
    }


def test_intermediate_scoring_does_linear_work():
    checkpoints = [
        step for step in range(1, 5001) if should_record_intermediate_score(step)
    ]
    assert checkpoints[:4] == [1, 2, 4, 8]
    assert sum(checkpoints) < 2 * 5000


def test_api_key_configuration_loads_without_sweep_manager(tmp_path):
    config = tmp_path / "api_keys.json"
    config.write_text('{"openai": [{"key": "test-key"}]}', encoding="utf-8")
    script = """
import sys

sys.modules['fle.eval.infra.sweep_manager'] = None
from fle.agents.llm.api_factory import _get_api_key_manager

factory = _get_api_key_manager()
assert factory is not None
assert factory(sys.argv[1]).get_key('openai') == 'test-key'
"""
    subprocess.run([sys.executable, "-c", script, str(config)], check=True)
