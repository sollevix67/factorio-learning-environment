import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from fle.commons.db_client import SQLliteDBClient, create_default_sqlite_db
from fle.commons.models.conversation import Conversation
from fle.commons.models.game_state import GameState
from fle.commons.models.program import Program
from fle.env.gym_env.observation import Observation
from fle.eval.algorithms.independent.trajectory_runner import GymTrajectoryRunner


def test_sqlite_upgrades_and_resumes_the_requested_process(tmp_path):
    database = str(tmp_path / "old.db")
    create_default_sqlite_db(database)
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("ALTER TABLE programs DROP COLUMN timing_metrics_json")
    create_default_sqlite_db(database)
    client = SQLliteDBClient(database_file=database)

    async def write_and_resume():
        for process_id in (23, 91):
            conversation = Conversation()
            conversation.add_user_message(f"Observation {process_id}")
            program = await client.create_program(
                Program(
                    code="pass",
                    conversation=conversation,
                    state=GameState("[]", [{}], None),
                    meta={"process_id": process_id},
                    version=7,
                    instance=0,
                    depth=4,
                )
            )
            if process_id == 23:
                checkpoint_id = program.id
        _, conversation, program_id, depth = await client.get_resume_state(7, 23, 0)
        assert program_id == checkpoint_id
        assert conversation.messages[0].content == "Observation 23"
        assert depth == 2

    asyncio.run(write_and_resume())


def test_sqlite_surfaces_a_permanent_error_without_retrying(tmp_path):
    database = str(tmp_path / "incomplete.db")
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("CREATE TABLE programs (id INTEGER PRIMARY KEY)")
    client = SQLliteDBClient(database_file=database)
    program = Program(code="pass", conversation=Conversation())

    with pytest.raises(sqlite3.OperationalError, match="no column named code"):
        asyncio.run(asyncio.wait_for(client.create_program(program), timeout=2))
    assert program.id is None


def test_trajectory_reuses_conversations_and_latest_world():
    latest = GameState("[]", [{"coal": 1}], None)
    older = GameState("[]", [{}], None)
    first_conversation, second_conversation = Conversation(), Conversation()
    runner = GymTrajectoryRunner.__new__(GymTrajectoryRunner)
    runner.config = SimpleNamespace(
        version=7, task=SimpleNamespace(starting_game_state=None)
    )
    runner.process_id = 23
    runner.agents = [
        SimpleNamespace(
            reset=Mock(),
            observation_formatter=SimpleNamespace(
                format=Mock(
                    return_value=SimpleNamespace(raw_str="Starting observation")
                )
            ),
        )
        for _ in range(3)
    ]
    get_resume_state = AsyncMock(
        side_effect=[
            (latest, first_conversation, 12, 4),
            (older, second_conversation, 11, 3),
            (None, None, None, None),
        ]
    )
    runner.db_client = SimpleNamespace(get_resume_state=get_resume_state)
    get_observation = Mock()
    runner.gym_env = SimpleNamespace(
        reset=Mock(), unwrapped=SimpleNamespace(get_observation=get_observation)
    )

    world, depth = asyncio.run(runner._initialize_trajectory_state())

    assert world is latest
    assert depth == [4, 3, 0]
    runner.gym_env.reset.assert_called_once_with(options={"game_state": latest})
    runner.agents[0].reset.assert_called_once_with(first_conversation)
    runner.agents[1].reset.assert_called_once_with(second_conversation)
    get_observation.assert_called_once_with(2)
    new_conversation = runner.agents[2].reset.call_args.args[0]
    assert new_conversation.messages[0].content == "Starting observation"


def test_trajectory_checkpoints_the_post_action_conversation(tmp_path, monkeypatch):
    database = str(tmp_path / "trajectory.db")
    create_default_sqlite_db(database)
    world = GameState("[]", [{"coal": 1}], None)
    conversation = Conversation()
    conversation.add_user_message("Before the action")

    async def observe_after_action(observation, previous_program):
        conversation.add_agent_message(previous_program.code)
        conversation.add_user_message(observation)

    policy = SimpleNamespace(
        code="pass",
        input_conversation=conversation.model_copy(deep=True),
        meta=SimpleNamespace(total_tokens=0, output_tokens=0, input_tokens=0),
    )
    runner = GymTrajectoryRunner.__new__(GymTrajectoryRunner)
    runner.config = SimpleNamespace(
        version=7, version_description="", task=SimpleNamespace(trajectory_length=1)
    )
    runner.agents = [
        SimpleNamespace(
            model="mock",
            conversation=conversation,
            generate_policy=AsyncMock(return_value=policy),
            update_conversation=observe_after_action,
        )
    ]
    runner.process_id = 23
    runner.db_client = SQLliteDBClient(database_file=database)
    runner.reset_states = False
    runner._initialize_trajectory_state = AsyncMock(return_value=(None, [0]))
    runner._log_trajectory_state = Mock()
    runner.logger = Mock()
    runner.gym_env = SimpleNamespace(
        step=Mock(
            return_value=(
                {"raw_text": "After the action"},
                0.0,
                False,
                False,
                {
                    "output_game_state": world,
                    "production_score": 0,
                    "error_occurred": False,
                    "achievements": {},
                },
            )
        )
    )
    monkeypatch.setattr(Observation, "from_dict", lambda data: data["raw_text"])

    async def run_and_resume():
        await runner.run()
        restored, history, _, depth = await runner.db_client.get_resume_state(7, 23, 0)
        assert restored.inventories == world.inventories
        assert history.messages[-1].content == "After the action"
        assert depth == 1

    asyncio.run(run_and_resume())


def test_mcp_reopened_repo_undo_restores_the_previous_checkpoint(tmp_path, monkeypatch):
    pytest.importorskip("fastmcp")
    pytest.importorskip("dulwich")
    from fle.env.protocols._mcp.repository import FactorioMCPRepository

    monkeypatch.chdir(tmp_path)
    instance = SimpleNamespace(tcp_port=27000, reset=Mock())
    state = GameState("[]", [{}], None)
    with patch.object(GameState, "from_instance", return_value=state):
        vcs = FactorioMCPRepository(instance)
    try:
        notes = Path(vcs.instance_repo_dir) / "project" / "notes.txt"
        notes.parent.mkdir()
        for description in ("draft", "reviewed", "published"):
            notes.write_text(description, encoding="utf-8")
            vcs.commit(state, description)
        expected_previous = vcs.undo_stack[-2]
        current = vcs.undo_stack[-1]
    finally:
        vcs.repo.close()

    reopened = FactorioMCPRepository(instance)
    try:
        instance.reset.side_effect = RuntimeError("Game restore failed")
        with pytest.raises(RuntimeError, match="Failed to restore checkpoint"):
            reopened.undo()
        assert reopened.undo_stack[-1] == current
        assert notes.read_text(encoding="utf-8") == "published"

        instance.reset.side_effect = None
        assert reopened.undo() == expected_previous
        assert notes.read_text(encoding="utf-8") == "reviewed"
        assert reopened.repo.refs[reopened.branch] == expected_previous.encode("utf-8")
        assert reopened.undo_stack[-1] == expected_previous
    finally:
        reopened.repo.close()
