import asyncio
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from fle.commons.db_client import SQLliteDBClient
from fle.commons.models.conversation import Conversation
from fle.commons.models.game_state import GameState
from fle.commons.models.generation_parameters import GenerationParameters
from fle.commons.models.program import Program
from fle.eval.algorithms.beam import ParallelBeamSearch
from fle.eval.algorithms.mcts import ObjectiveMCTS, ParallelMCTS, PlanningMCTS
from fle.eval.algorithms.mcts.samplers.kld_achievement_sampler import (
    KLDiversityAchievementSampler,
)


def test_beam_budget_does_not_cancel_other_tasks_and_saves_resumable_heads(tmp_path):
    async def run():
        database = SQLliteDBClient(database_file=str(tmp_path / "beam.db"))
        await database.initialize()
        group = SimpleNamespace(group_id=0)
        search = ParallelBeamSearch.__new__(ParallelBeamSearch)
        search.beam_groups = [group]
        search.config = SimpleNamespace(beam_width=1)
        search.logger = Mock()
        search.current_depth = 0
        search.version = 1
        search.version_description = "model:gpt-4o\ntype:beam"
        search.db_client = database
        stop = asyncio.Event()
        observer = asyncio.create_task(stop.wait())
        search._monitor_progress = stop.wait
        state = GameState(entities="[]", inventories=[{}], research=None)
        previous = Program(
            code="print('previous')",
            value=100,
            state=state,
            conversation=Conversation(),
        )
        latest = Program(
            code="print('latest')", value=1, state=state, conversation=Conversation()
        )
        search._generate_group_candidates = AsyncMock(
            side_effect=[[previous], [latest]]
        )

        try:
            await search._run_beam_iteration(1)
            assert search._generate_group_candidates.await_count == 1
            assert group.current_program is previous
            await search._run_beam_iteration(2)
            assert search.current_depth == 2
            assert not observer.done()
            assert await database.version_exists(1)
            assert (await database.get_version_metadata(1))["model"] == "gpt-4o"
            heads = await database.get_beam_heads(1, beam_width=4)
            assert [(head.code, head.depth) for head in heads] == [(latest.code, 1)]
            sampler = KLDiversityAchievementSampler(database)
            assert (await sampler.sample_parent(version=1)).code in {
                previous.code,
                latest.code,
            }

            candidate = Program(code="next", state=state, conversation=Conversation())
            invalid = Program(code="invalid", state=state, conversation=Conversation())
            invalid.code = None
            search.beam_groups.append(SimpleNamespace(group_id=1))
            with pytest.raises(sqlite3.IntegrityError):
                await search._update_beam_groups([candidate, invalid])
            assert search.current_depth == 2
            assert group.current_program is latest
            assert (await database.get_beam_heads(1, beam_width=4))[0].id == latest.id
        finally:
            stop.set()
            await asyncio.gather(observer, return_exceptions=True)

    asyncio.run(run())


def test_parallel_objective_mcts_runs_first_iteration():
    async def run():
        objective = ObjectiveMCTS.__new__(ObjectiveMCTS)
        objective.evaluator = Mock()
        objective.sampler = SimpleNamespace(sample_parent=AsyncMock(return_value=None))
        objective.initial_state = Mock()
        objective.system_prompt = "Build a factory"
        objective.version = 1
        objective.llm = SimpleNamespace(model="gpt-4o")
        objective.logit_bias = {}
        objective._generate_programs_batch = AsyncMock(return_value=[])

        parallel = ParallelMCTS.__new__(ParallelMCTS)
        parallel.logger = Mock()
        group = SimpleNamespace(group_id=0, active_instances=[object()], mcts=objective)
        await parallel._run_group_search(group, 1, False)
        objective._generate_programs_batch.assert_awaited_once()
        objective.evaluator.set_iteration.assert_called_once_with(0, 1)

    asyncio.run(run())


def test_planning_mcts_awaits_provider_and_reads_typed_choices():
    planning = PlanningMCTS.__new__(PlanningMCTS)
    planning.formatter = Mock()
    planning.version = 1
    planning.version_description = "planning"
    reply = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Build a furnace"))]
    )
    planning.llm = SimpleNamespace(acall=AsyncMock(return_value=reply))

    output = asyncio.run(
        planning._generate_natural_language_batch(
            Conversation(), GenerationParameters(model="gpt-4o", n=1), {}
        )
    )
    assert [entry.response for entry in output] == ["Build a furnace"]
    planning.llm.acall.assert_awaited_once()


def test_vqa_exports_keep_both_batches_in_the_same_split(tmp_path, monkeypatch):
    from data.vqa.hook import VQAPairsSerializer
    from data.vqa.upload import generate_dataset_card
    from data.vqa.utils import get_split_name

    monkeypatch.setenv("VQA_DATASET_DIR", str(tmp_path))
    serializer = VQAPairsSerializer()
    first = serializer.save_qa_pairs(
        [{"question": "Where?", "answer": "first"}], "terrain_task"
    )
    second = serializer.save_qa_pairs(
        [{"question": "Where?", "answer": "second"}], "terrain_task"
    )

    assert first != second
    assert get_split_name(first.name) == get_split_name(second.name) == "terrain_task"
    assert json.loads(first.read_text(encoding="utf-8"))["answer"] == "first"
    assert json.loads(second.read_text(encoding="utf-8"))["answer"] == "second"
    assert "| terrain_task | 2 |" in generate_dataset_card(tmp_path)


def test_crawler_retries_timeout_and_marks_explicit_rejection(monkeypatch):
    module = pytest.importorskip("data.plans.plan_crawler")
    crawler = module.FactorioCrawler.__new__(module.FactorioCrawler)
    crawler.worker_id = 0
    url = "https://example.invalid/guide"
    crawler.search_guides = Mock(return_value={"organic": [{"link": url}]})
    crawler.is_url_visited = Mock(return_value=False)
    crawler.fetch_page_content = Mock(return_value="How to smelt iron ore")
    crawler.save_raw_content = Mock()
    crawler.mark_url_visited = Mock()
    rejected = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="false"))]
    )
    crawler.client = Mock()
    crawler.client.chat.completions.create.side_effect = [TimeoutError(), rejected]
    monkeypatch.setattr(module.time, "sleep", lambda _: None)

    crawler.process_all(["smelting"])
    crawler.mark_url_visited.assert_not_called()
    crawler.process_all(["smelting"])
    crawler.mark_url_visited.assert_called_once_with(url)
