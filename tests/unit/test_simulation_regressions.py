import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, local
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from slpp import SLPP

from fle.commons.models.research_state import ResearchState
from fle.env.a2a_namespace import A2AFactorioNamespace
from fle.env.entities import Inventory, Position
from fle.env.gym_env.environment import FactorioGymEnv
from fle.env.gym_env.observation import Observation
from fle.env.tools.admin.load_entity_state.client import LoadEntityState
from fle.env.tools.agent.sleep import client as sleep_client
from fle.env.utils.rcon import _lua2python


def test_rcon_uses_independent_parsers_without_replacing_stdout(monkeypatch):
    stdout = sys.stdout
    ready = Barrier(2)
    instances = []
    original_decode = SLPP.decode

    def decode(self, response):
        instances.append(self)
        ready.wait(3)
        return original_decode(self, response)

    def parse(count):
        response, _ = _lua2python("count", f'{{["a"] = true, ["b"] = {count}}}')
        return response

    monkeypatch.setattr(SLPP, "decode", decode)
    with ThreadPoolExecutor(2) as executor:
        assert list(executor.map(parse, [2, 4])) == [
            {"a": True, "b": 2},
            {"a": True, "b": 4},
        ]
    assert instances[0] is not instances[1]
    assert sys.stdout is stdout


@pytest.mark.parametrize("result", [{}, False, "restore refused"])
def test_entity_loader_reports_factorio_failure(result):
    loader = LoadEntityState.__new__(LoadEntityState)
    loader.player_index = 1
    loader.execute = Mock(return_value=(result, 0))
    with pytest.raises(RuntimeError, match="could not restore entity state"):
        loader([])


@pytest.mark.parametrize("responses,deadline", [([False, True], None), ([False], 0.18)])
def test_sleep_respects_the_action_deadline_and_reports_wall_time(
    monkeypatch, responses, deadline
):
    elapsed = 0.0

    def advance(duration):
        nonlocal elapsed
        elapsed += duration

    monkeypatch.setattr(sleep_client, "monotonic", lambda: elapsed)
    monkeypatch.setattr(sleep_client, "sleep", advance)
    monkeypatch.setattr(sleep_client.Sleep, "_local", local())
    sleeper = sleep_client.Sleep.__new__(sleep_client.Sleep)
    sleeper.game_state = SimpleNamespace(instance=SimpleNamespace(get_speed=lambda: 10))
    sleeper.connection = SimpleNamespace(
        rcon_client=SimpleNamespace(rcon_socket=None, action_deadline=deadline)
    )
    results = iter(responses)
    sleeper.execute = Mock(
        side_effect=lambda *args: (next(results, False) if args else 1000, 0)
    )

    if deadline is None:
        assert sleeper(1)
        assert sleeper.get_step_sleep_duration() == pytest.approx(0.15)
    else:
        with pytest.raises(TimeoutError, match="60 ticks"):
            sleeper(1)
        assert sleeper.get_step_sleep_duration() == pytest.approx(deadline)

    assert sleeper.execute.call_args_list[:3] == [call(), call(1000, 60), call(1000, 60)]


def test_observation_accepts_legacy_empty_research():
    observation = Observation.from_dict(
        {"research": {"current_research": "None", "progress": "None"}}
    )
    assert observation.research.current_research is None
    assert observation.to_dict()["research"]["progress"] == []


def test_gym_delivers_messages_with_equal_timestamps_once():
    def message(id):
        part = SimpleNamespace(root=SimpleNamespace(text=id))
        return SimpleNamespace(
            message_id=id, parts=[part], metadata={"sender": "a", "timestamp": 10.25}
        )

    messages = [message("first")]
    namespace = SimpleNamespace(
        a2a_handler=SimpleNamespace(get_messages=lambda: messages),
        get_entities=list,
        inspect_inventory=Inventory,
        _save_research_state=lambda: ResearchState({}, None, 0.0, [], {}),
        _get_production_stats=dict,
        get_functions=list,
        player_location=Position(x=0, y=0),
    )
    namespace.get_messages = lambda: A2AFactorioNamespace.get_messages(namespace)
    instance = SimpleNamespace(
        num_agents=1,
        namespaces=[namespace],
        get_speed=lambda: 1.0,
        get_elapsed_ticks=lambda: 0,
    )
    env = FactorioGymEnv(instance, enable_vision=False)
    first = env.get_observation().messages
    assert [(msg.content, msg.timestamp) for msg in first] == [("first", 10.25)]
    messages.append(message("second"))
    assert [msg.content for msg in env.get_observation().messages] == ["second"]
    assert not env.get_observation().messages
