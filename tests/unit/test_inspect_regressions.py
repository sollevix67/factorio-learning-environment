import asyncio
import os
import socket
import subprocess
import sys
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from inspect_ai.model import GenerateConfig
from inspect_ai.scorer import Target

from fle import run as cli
from fle.eval.inspect.integration import eval_set, scorers, simple_server_pool
from fle.eval.inspect.integration.solver import (
    call_factorio,
    openrouter_generation_options,
    should_record_intermediate_score,
)
from fle.eval.inspect.sandbox import sandbox_eval_set, sandbox_solver


@pytest.mark.parametrize("explicit_endpoint", [False, True])
def test_server_pool_waits_for_the_only_server(monkeypatch, explicit_endpoint):
    monkeypatch.delenv("FACTORIO_SERVER_ADDRESS", raising=False)
    monkeypatch.delenv("FACTORIO_SERVER_PORT", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "configured-test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEYS", "test-key-1,test-key-2")
    monkeypatch.setenv("PORT_OFFSET", "0")
    discover = Mock(return_value=(["127.0.0.1"], [34197], [27000]))
    monkeypatch.setattr(simple_server_pool, "get_local_container_ips", discover)
    if explicit_endpoint:
        monkeypatch.setenv("FACTORIO_SERVER_ADDRESS", "127.0.0.1")
        monkeypatch.setenv("FACTORIO_SERVER_PORT", "27000")

    async def run():
        pool = simple_server_pool.SimpleServerPool(max_servers=32)
        assert await pool.get_run_idx() == 0
        pending = asyncio.create_task(pool.get_run_idx())
        await asyncio.sleep(0)
        assert not pending.done()

        await pool.release_run_idx(0)
        await pool.release_run_idx(0)
        assert await asyncio.wait_for(pending, timeout=1) == 0
        assert pool.get_available_count() == 0
        await pool.release_run_idx(0)

    asyncio.run(run())
    assert discover.call_count == (0 if explicit_endpoint else 1)
    assert os.environ["ANTHROPIC_API_KEY"] == "configured-test-key"


def test_factorio_call_yields_and_keeps_the_server_until_the_worker_finishes(
    monkeypatch,
):
    monkeypatch.setenv("FACTORIO_SERVER_ADDRESS", "127.0.0.1")
    monkeypatch.setenv("FACTORIO_SERVER_PORT", "27000")

    async def run():
        pool = simple_server_pool.SimpleServerPool(max_servers=1)
        started = asyncio.Event()
        finish = Event()
        loop = asyncio.get_running_loop()

        def step():
            loop.call_soon_threadsafe(started.set)
            assert finish.wait(timeout=5)

        async def trajectory():
            run_idx = await pool.get_run_idx()
            try:
                await call_factorio(step)
            finally:
                await pool.release_run_idx(run_idx)

        running = asyncio.create_task(trajectory())
        await asyncio.wait_for(started.wait(), timeout=2)
        waiting = asyncio.create_task(pool.get_run_idx())
        try:
            for _ in range(2):
                running.cancel()
                await asyncio.sleep(0)
                assert not running.done()
                assert not waiting.done()
        finally:
            finish.set()

        with pytest.raises(asyncio.CancelledError):
            await running
        assert await asyncio.wait_for(waiting, timeout=2) == 0

    asyncio.run(run())


@pytest.mark.parametrize("name", eval_set.OPEN_PLAY_SOLVERS)
def test_throughput_rejects_open_play_solvers(monkeypatch, name):
    monkeypatch.setenv("FLE_SOLVER", name)
    with pytest.raises(ValueError, match="incompatible"):
        eval_set.iron_ore_throughput()


def test_open_play_rejects_controlled_solver(monkeypatch):
    monkeypatch.setenv("FLE_SOLVER", "controlled")
    with pytest.raises(ValueError, match="incompatible"):
        eval_set.open_play_production()


def test_sandbox_rejects_unsupported_solver(monkeypatch):
    monkeypatch.setenv("FLE_SOLVER", "text_only")
    with pytest.raises(ValueError, match="incompatible"):
        sandbox_eval_set.open_play_production()


def test_sandbox_cli_defaults_to_a_sandbox_task(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["fle", "inspect-eval", "--sandbox"])
    monkeypatch.setattr(cli, "_sandbox_image_exists", lambda: False)
    build = Mock(return_value=True)
    run = Mock()
    monkeypatch.setattr(cli, "sandbox_build", build)
    monkeypatch.setattr(cli.subprocess, "run", run)

    with patch.dict(os.environ):
        cli.main()

    build.assert_called_once_with()
    command = run.call_args.args[0]
    assert command[:2] == ["inspect", "eval"]
    assert command[2].endswith("sandbox_eval_set.py@iron_ore_throughput")


def test_sandbox_build_uses_the_files_in_the_installed_wheel(monkeypatch, tmp_path):
    pkg = tmp_path / "site-packages" / "fle"
    sandbox = pkg / "eval/inspect/sandbox"
    build_files = sandbox / "build-files"
    build_files.mkdir(parents=True)
    (build_files / "pyproject.toml").write_text("[project]", encoding="utf-8")
    (build_files / "README.md").write_text("FLE", encoding="utf-8")
    (sandbox / "Dockerfile").touch()
    monkeypatch.setattr(cli.importlib.resources, "files", lambda _: pkg)
    seen_contexts = []

    def docker_build(command, check):
        assert check and command[:2] == ["docker", "build"]
        context = Path(command[-1])
        assert Path(command[3]).is_file()
        assert (context / "pyproject.toml").read_text(encoding="utf-8") == "[project]"
        assert (context / "README.md").read_text(encoding="utf-8") == "FLE"
        assert not (context / "fle/eval/inspect/sandbox/build-files").exists()
        seen_contexts.append(context)

    monkeypatch.setattr(cli.subprocess, "run", docker_build)

    assert cli.sandbox_build(force=True)
    assert len(seen_contexts) == 1
    assert not seen_contexts[0].exists()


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
        "execute": {
            "score": 8,
            "production_score": 1000,
            "reward": 8,
            "sleep_duration": 0.25,
        },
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
    generate = AsyncMock(return_value=output)
    monkeypatch.setattr(
        sandbox_solver,
        "get_model",
        lambda: SimpleNamespace(generate=generate),
    )
    monkeypatch.setattr(sandbox_solver, "store_as", lambda _: trajectory)
    monkeypatch.setattr(scorers, "apply_intermediate_scoring", AsyncMock())
    state = SimpleNamespace(
        metadata={"env_id": task_key, "trajectory_length": 1}, messages=[]
    )

    asyncio.run(sandbox_solver.factorio_sandbox_controlled_solver()(state))

    assert trajectory.final_score == 8
    assert trajectory.scores == [8]
    assert trajectory.sleep_durations == [0.25]
    assert GenerateConfig(**generate.await_args.kwargs["config"]).extra_body is None


def test_openrouter_transform_uses_provider_options():
    model = MagicMock()
    model.__str__.return_value = "openrouter/test-provider/test-model"
    model.config = GenerateConfig(extra_body={"usage": {"include": True}})

    config = GenerateConfig(**openrouter_generation_options(model))

    assert config.extra_body == {
        "usage": {"include": True},
        "transforms": ["middle-out"],
    }


def test_bridge_execute_omits_the_game_snapshot(monkeypatch):
    if not hasattr(socket, "AF_UNIX"):
        monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    from fle.eval.inspect.sandbox import bridge_service

    snapshot = Mock()
    env = SimpleNamespace(
        step=Mock(
            return_value=(
                {"score": 8},
                8,
                False,
                False,
                {"output_game_state": snapshot, "sleep_duration": 0.25},
            )
        ),
        background_step=Mock(),
    )
    monkeypatch.setattr(bridge_service, "_gym_env", env)
    handler = SimpleNamespace(_read_body=lambda: {"code": "pass"}, _send_json=Mock())

    bridge_service.BridgeHandler._handle_execute(handler)

    payload = handler._send_json.call_args.args[0]
    assert payload["sleep_duration"] == 0.25
    assert "game_state_raw" not in payload
    snapshot.to_raw.assert_not_called()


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
