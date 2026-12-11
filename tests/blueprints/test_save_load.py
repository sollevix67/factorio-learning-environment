import base64
import json
import time
import zlib

import pytest

from fle.commons.models.game_state import GameState
from fle.env.entities import Position, Direction
from fle.env.game_types import Prototype


@pytest.fixture()
def game(instance):
    instance.initial_inventory = {
        "burner-mining-drill": 5,
        "electric-mining-drill": 20,
        "small-electric-pole": 10,
        "underground-belt": 10,
        "small-lamp": 10,
        "stone-furnace": 10,
        "burner-inserter": 10,
        "transport-belt": 100,
        "iron-chest": 1,
        "wooden-chest": 2,
        "iron-ore": 5,
        "coal": 50,
        "assembling-machine-1": 1,
        "inserter": 10,
    }
    instance.reset()
    yield instance.namespace


def decode_blueprint(encoded_data):
    """
    Decode a Factorio blueprint from Base64
    Returns both the encoded and decoded data
    """
    try:
        # Remove the "0" version prefix if present
        if encoded_data.startswith("0"):
            encoded_data = encoded_data[1:]

        # Decode Base64
        decoded_data = base64.b64decode(encoded_data)

        # Decompress if needed (Factorio uses zlib compression)
        try:
            decompressed_data = zlib.decompress(decoded_data)
            decoded_json = json.loads(decompressed_data)
        except zlib.error:
            # If decompression fails, try parsing directly (might not be compressed)
            decoded_json = json.loads(decoded_data)

        return {"encoded": encoded_data, "decoded": decoded_json}
    except Exception:
        return None


def test_fail_on_incorrect_blueprint(game):
    assert not game._load_blueprint("BLHA", Position(x=0, y=0))


def test_belt_inserter_chain(game):
    # Test belt and inserter chain
    belt1 = game.place_entity(
        Prototype.TransportBelt, Direction.EAST, Position(x=0, y=0)
    )
    game.place_entity(Prototype.TransportBelt, Direction.EAST, Position(x=1, y=0))
    game.place_entity(Prototype.Inserter, Direction.NORTH, Position(x=1, y=1))
    chest = game.place_entity(
        Prototype.WoodenChest, Direction.NORTH, Position(x=1, y=2)
    )

    game.insert_item(Prototype.IronOre, belt1, quantity=5)
    game.insert_item(Prototype.Coal, chest, quantity=5)

    entities = game._save_entity_state(distance=30, player_entities=True)
    game.reset()
    assert game._load_entity_state(entities)
    pass


@pytest.mark.parametrize("legacy_snapshot", [False, True])
def test_save_load1(game, monkeypatch, legacy_snapshot):
    instance = game.instance
    furnace = game.place_entity(
        Prototype.StoneFurnace, Direction.UP, Position(x=5, y=0)
    )
    game.insert_item(Prototype.Coal, furnace, quantity=5)
    game.insert_item(Prototype.IronOre, furnace, quantity=5)
    game.sleep(1)
    instance.pause()
    monkeypatch.setattr(instance.game_control, "reset_paused", True)

    read_tick = "/sc rcon.print(game.tick)"
    tick = instance.rcon_client.send_command(read_tick)
    entities = game._save_entity_state(distance=30, player_entities=True)
    saved_burner = next(
        entity["burner"] for entity in entities if entity["name"] == "stone-furnace"
    )
    assert saved_burner["currently_burning"] == "coal"
    expected_burner = saved_burner.copy()
    if legacy_snapshot:
        saved_burner["currently_burning"] = "[LuaItemPrototype: coal (item)]"

    instance.reset()
    assert game._load_entity_state(entities)
    restored_entities = game._save_entity_state(distance=30, player_entities=True)
    restored_burner = next(
        entity["burner"]
        for entity in restored_entities
        if entity["name"] == "stone-furnace"
    )
    assert instance.rcon_client.send_command(read_tick) == tick
    assert restored_burner == expected_burner


def test_snapshot_restores_buildings_far_from_origin(game):
    instance = game.instance
    rcon = instance.rcon_client
    rcon.send_command(
        "/sc local surface = game.surfaces[1]; "
        'surface.set_tiles({{name="grass-1", position={520, 0}}}); '
        'surface.create_entity{name="transport-belt", position={520.5, 0.5}, force="player"}'
    )
    count_belts = (
        "/sc rcon.print(game.surfaces[1].count_entities_filtered"
        '{position={520.5, 0.5}, radius=1, name="transport-belt"})'
    )
    assert rcon.send_command(count_belts) == "1"

    instance.reset(GameState.parse_raw(GameState.from_instance(instance).to_raw()))

    assert rcon.send_command(count_belts) == "1"


def test_snapshot_restores_fluids_and_modules(game):
    instance = game.instance
    rcon = instance.rcon_client
    rcon.send_command(
        "/sc local surface = game.surfaces[1]; "
        "local tiles = {}; "
        'for x=14,36 do for y=14,26 do table.insert(tiles, {name="grass-1", position={x,y}}) end end; '
        "surface.set_tiles(tiles); "
        'local tank = surface.create_entity{name="storage-tank", position={17.5,20.5}, force="player"}; '
        'tank.fluidbox[1] = {name="water", amount=500, temperature=15}; '
        'local boiler = surface.create_entity{name="boiler", position={23.5,20.5}, force="player"}; '
        'boiler.fluidbox[2] = {name="steam", amount=25, temperature=165}; '
        'local assembler = surface.create_entity{name="assembling-machine-3", position={29.5,20.5}, force="player"}; '
        'assembler.set_recipe("iron-gear-wheel"); '
        'assembler.get_module_inventory().insert{name="speed-module",count=1}; '
        'local lab = surface.create_entity{name="lab", position={34.5,20.5}, force="player"}; '
        'lab.get_module_inventory().insert{name="speed-module",count=1}'
    )
    measure = (
        "/sc local surface = game.surfaces[1]; "
        'local tank = surface.find_entity("storage-tank", {17.5,20.5}); '
        'local boiler = surface.find_entity("boiler", {23.5,20.5}); '
        'local assembler = surface.find_entity("assembling-machine-3", {29.5,20.5}); '
        'local lab = surface.find_entity("lab", {34.5,20.5}); '
        "local steam = boiler.fluidbox[2]; "
        'rcon.print((tank.fluidbox[1] and tank.fluidbox[1].amount or 0)..","..'
        '(steam and steam.amount or 0)..","..(steam and steam.temperature or 0)..","..'
        'assembler.get_module_inventory().get_item_count("speed-module")..","..'
        'lab.get_module_inventory().get_item_count("speed-module"))'
    )
    expected = "500,25,165,1,1"
    assert rcon.send_command(measure) == expected
    snapshot = GameState.from_instance(instance)
    entities = json.loads(zlib.decompress(base64.b64decode(snapshot.entities)))
    tank = next(entity for entity in entities if entity["name"] == "storage-tank")
    tank["fluid_box"] = list(tank["fluid_box"].values())
    snapshot.entities = base64.b64encode(zlib.compress(json.dumps(entities).encode())).decode()

    instance.reset(GameState.parse_raw(snapshot.to_raw()))

    assert rcon.send_command(measure) == expected


def test_benchmark(game):
    furnace = game.place_entity(
        Prototype.StoneFurnace, Direction.UP, Position(x=5, y=0)
    )
    game.insert_item(Prototype.Coal, furnace, quantity=5)
    game.insert_item(Prototype.IronOre, furnace, quantity=5)
    game.move_to(Position(x=20, y=20))

    save_times = []
    load_times = []
    lengths = []
    # TODO: This test gets stuck for macbook m4 for 100 iterations
    for i in range(10):
        save_start = time.time()
        entities = game._save_entity_state(distance=100, encode=True, compress=True)
        lengths.append(len(entities))
        save_end = time.time()

        game.reset()

        load_start = time.time()
        game._load_entity_state(entities, decompress=True)
        load_end = time.time()

        save_times.append(save_end - save_start)
        load_times.append(load_end - load_start)
    print()
    print(
        f"Average save time: {(sum(save_times) / len(save_times)) * 1000} milliseconds (player entities)"
    )
    print(
        f"Average load time: {(sum(load_times) / len(load_times)) * 1000} milliseconds (player entities)"
    )
    print(f"Average length of saved data: {sum(lengths) / len(lengths)} bytes")
