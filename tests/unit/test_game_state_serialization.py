"""Regression tests: GameState serialization must not wipe agent inventories.

Inventory (fle/env/entities.py) is a pydantic model with extra="allow", so
item counts live in __pydantic_extra__ and `inventory.__dict__` is always {}.
GameState.to_raw() and the reset tool client previously serialized
inventories via __dict__, which silently emptied every agent inventory in
saved snapshots and on every GameState restore.
"""

import json
import pickle
from unittest.mock import Mock

from fle.commons.models.game_state import GameState
from fle.env.entities import Inventory


class TestGameStateToRaw:
    def test_preserves_pydantic_extra_inventories(self):
        gs = GameState(
            entities="abc",
            inventories=[Inventory(**{"iron-plate": 10, "coal": 5})],
            research=None,
        )
        raw = json.loads(gs.to_raw())
        assert raw["inventories"] == [{"iron-plate": 10, "coal": 5}]

    def test_accepts_plain_dict_inventories(self):
        gs = GameState(entities="abc", inventories=[{"stone": 3}], research=None)
        raw = json.loads(gs.to_raw())
        assert raw["inventories"] == [{"stone": 3}]

    def test_multiagent_roundtrip_through_parse_raw(self):
        gs = GameState(
            entities="abc",
            inventories=[
                Inventory(**{"iron-plate": 10}),
                Inventory(**{"copper-cable": 7, "coal": 1}),
            ],
            research=None,
        )
        restored = GameState.parse_raw(gs.to_raw())
        assert restored.inventories == [
            {"iron-plate": 10},
            {"copper-cable": 7, "coal": 1},
        ]

    def test_snapshot_keeps_serializable_agent_variables(self):
        namespace = Mock()
        values = {"count": 2, "label": "ore", "stock": {"ore": [2, 3, None]}}
        namespace.persistent_vars = {**values, "unsupported": lambda: None}
        namespace._save_entity_state.return_value = "entities"
        namespace._save_research_state.return_value = None
        namespace.inspect_inventory.return_value = {}
        namespace.get_messages.return_value = []
        instance = Mock(first_namespace=namespace, namespaces=[namespace])

        snapshot = GameState.from_instance(instance)
        restored = GameState.parse_raw(snapshot.to_raw())

        assert pickle.loads(restored.namespaces[0]) == values
        namespace._save_entity_state.assert_called_once_with(
            distance=None, compress=True, encode=True
        )

    def test_parse_preserves_legacy_single_agent_snapshots(self):
        variables = pickle.dumps({"count": 2})
        restored = GameState.parse_raw(
            json.dumps(
                {
                    "entities": "entities",
                    "inventory": {"iron-ore": 3},
                    "namespace": variables.hex(),
                    "research": None,
                }
            )
        )
        assert restored.inventories == [{"iron-ore": 3}]
        assert restored.namespaces == [variables]


class TestResetClientInventorySerialization:
    def test_inventory_objects_serialize_to_item_counts(self):
        """The reset tool sends inventories to Lua as JSON; Inventory objects
        must serialize to their item counts, not to an empty __dict__."""
        from fle.env.tools.admin.reset.client import Reset

        # Replicate the client's serialization logic on a mixed input list
        # without needing a live connection: exercise __call__'s conversion
        # by monkeypatching execute.
        captured = {}

        class FakeReset(Reset):
            def __init__(self):  # bypass Tool/connection setup entirely
                pass

            def execute(self, inventories_json, *args):
                captured["json"] = inventories_json
                return True, 0.0

        FakeReset()(
            inventories=[Inventory(**{"iron-plate": 4}), {"stone": 2}],
            reset_position=False,
        )
        sent = json.loads(captured["json"])
        assert sent == [{"iron-plate": 4}, {"stone": 2}]
