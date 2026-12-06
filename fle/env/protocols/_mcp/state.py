from contextlib import redirect_stdout
import json
import logging
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Any

from fle.env import FactorioInstance
from fle.commons.cluster_ips import get_local_container_ips

from fle.env.protocols._mcp.models import FactorioServer, Recipe, ResourcePatch
from fle.env.protocols._mcp.repository import FactorioMCPRepository

logger = logging.getLogger(__name__)


class FactorioMCPState:
    """Manages the state of the Factorio MCP server"""

    def __init__(self):
        self.available_servers: Dict[int, FactorioServer] = {}  # instance_id -> server
        self.active_server: Optional[FactorioInstance] = None
        self.server_entities: Dict[
            int, Dict[str, Any]
        ] = {}  # instance_id -> {entity_id -> entity}
        self.server_resources: Dict[
            int, Dict[str, ResourcePatch]
        ] = {}  # instance_id -> {resource_id -> resource}
        self.recipes: Dict[str, Recipe] = {}  # Global recipes
        self.recipes_loaded = (
            False  # Flag to track if recipes have been loaded from file
        )
        self.checkpoints: Dict[
            int, Dict[str, str]
        ] = {}  # instance_id -> {checkpoint_name -> save file path}
        self.current_task: Optional[str] = None
        self.last_entity_update = 0
        self.vcs_repos: Dict[
            int, "FactorioMCPRepository"
        ] = {}  # instance_id -> VCS repo

    def create_factorio_instance(self, instance_id: int) -> FactorioInstance:
        server = self.available_servers[instance_id]
        with redirect_stdout(sys.stderr):
            return FactorioInstance(
                address=server.address,
                tcp_port=server.tcp_port,
                all_technologies_researched=False,
                reset_on_init=False,
            )

    async def scan_for_servers(self, ctx=None) -> List[FactorioServer]:
        """Discover RCON servers without initializing their games."""
        with redirect_stdout(sys.stderr):
            ips, _, tcp_ports = get_local_container_ips()
        servers = {}
        for instance_id, (address, tcp_port) in enumerate(zip(ips, tcp_ports)):
            if ctx:
                await ctx.report_progress(instance_id, len(ips))
            server = FactorioServer(
                address=address,
                tcp_port=int(tcp_port),
                instance_id=instance_id,
                name=f"Factorio Server {instance_id + 1}",
                last_checked=time.time(),
            )
            try:
                with redirect_stdout(sys.stderr):
                    client, connected_address = FactorioInstance.connect_to_server(
                        server.address, server.tcp_port
                    )
                    client.close()
                server.is_active = connected_address == server.address
            except Exception as exc:
                server.system_response = str(exc)
            server.connected = self.matches_active_server(server)
            servers[instance_id] = server
            self.checkpoints.setdefault(instance_id, {})
        self.available_servers = servers
        return list(servers.values())

    def matches_active_server(self, server: FactorioServer) -> bool:
        instance = self.active_server
        return (
            instance is not None
            and instance.address == server.address
            and instance.tcp_port == server.tcp_port
        )

    async def connect_to_server(self, instance_id: int) -> bool:
        """Attach to a discovered game without refreshing its state."""
        server = self.available_servers.get(instance_id)
        if server is None or not server.is_active:
            return False
        if (
            self.matches_active_server(server)
            and self.active_server.is_rcon_connected()
        ):
            return True

        try:
            self.disconnect()
            instance = self.create_factorio_instance(instance_id)
            if instance.address != server.address:
                instance.cleanup()
                return False
        except Exception:
            logger.exception("Error connecting to Factorio server %s", server.name)
            return False

        self.active_server = instance
        server.connected = True
        await self.refresh_game_data(instance_id)
        return True

    def disconnect(self) -> None:
        instance, self.active_server = self.active_server, None
        self.vcs_repos.clear()
        for server in self.available_servers.values():
            server.connected = False
        if instance is not None:
            instance.cleanup()

    def get_vcs(self):
        """Get the VCS repository for the active server"""
        if not self.active_server:
            return None

        instance_id = self.active_server.tcp_port
        if instance_id not in self.vcs_repos:
            self.vcs_repos[instance_id] = FactorioMCPRepository(self.active_server)

        return self.vcs_repos[instance_id]

    async def refresh_game_data(self, instance_id: int):
        """Refresh game data for a specific server instance"""
        if instance_id not in self.available_servers:
            return False

        self.last_entity_update = time.time()
        return True

    def load_recipes_from_file(self) -> Dict[str, Recipe]:
        """Load recipes from the jsonl file"""
        if self.recipes_loaded:
            return self.recipes

        recipes_path = (
            Path(__file__).parent.parent / "data" / "recipes" / "recipes.jsonl"
        )

        if not recipes_path.exists():
            # Fall back to absolute path if relative path fails
            recipes_path = Path(
                "/Users/jackhopkins/PycharmProjects/PaperclipMaximiser/data/recipes/recipes.jsonl"
            )

        try:
            recipes = {}
            with open(recipes_path, "r") as f:
                for line in f:
                    if line.strip():
                        try:
                            recipe_data = json.loads(line)
                            # Extract top-level ingredients and results
                            ingredients = recipe_data.get("ingredients", [])
                            # For simplicity, we'll use just the name and amount from ingredients
                            simplified_ingredients = []
                            for ingredient in ingredients:
                                simplified_ingredients.append(
                                    {
                                        "name": ingredient.get("name", ""),
                                        "amount": ingredient.get("amount", 1),
                                    }
                                )

                            # Most recipes don't have a results field in the JSONL, so we'll create one
                            results = [
                                {"name": recipe_data.get("name", ""), "amount": 1}
                            ]

                            recipes[recipe_data["name"]] = Recipe(
                                name=recipe_data["name"],
                                ingredients=simplified_ingredients,
                                results=results,
                                energy_required=1.0,  # Default value as it's not in the JSONL
                            )
                        except json.JSONDecodeError:
                            print(f"Warning: Could not parse recipe line: {line}")
                        except KeyError as e:
                            print(f"Warning: Missing key in recipe: {e}")
                        except Exception as e:
                            print(f"Warning: Error processing recipe: {e}")

            self.recipes_loaded = True
            return recipes
        except Exception as e:
            print(f"Error loading recipes from file: {e}")
            raise e
