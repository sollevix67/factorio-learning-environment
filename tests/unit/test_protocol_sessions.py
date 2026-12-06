import asyncio
from importlib import import_module
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from PIL import Image
import pytest

from fle.agents.agent_abc import create_default_agent_card
from fle.commons.models.rendered_image import RenderedImage
from fle.env.protocols.a2a import server
from fle.env.protocols.a2a.handler import A2AProtocolHandler
from fle.env.protocols.a2a.models import Message, Part


def test_a2a_registers_and_exchanges_messages(monkeypatch):
    registry = server.AgentRegistry()
    monkeypatch.setattr(server, "registry", registry)
    manager = server.ServerManager()
    sender = A2AProtocolHandler(
        "sender", manager.server_url, create_default_agent_card("sender")
    )
    recipient = A2AProtocolHandler(
        "recipient", manager.server_url, create_default_agent_card("recipient")
    )

    async def request(method, params):
        response = await server.handle_jsonrpc(
            server.JSONRPCRequest(method=method, params=params)
        )
        assert response.error is None
        return response.result

    def sync_request(method, params):
        return asyncio.run(request(method, params))

    for handler in (sender, recipient):
        monkeypatch.setattr(handler, "_make_request", request)
        monkeypatch.setattr(handler, "_make_sync_request", sync_request)

    async def run_session():
        async with sender, recipient:
            assert registry.get_agent("sender")["card"]["name"] == "sender"
            message = Message(
                messageId="message-1",
                role="agent",
                parts=[Part(text="Hello")],
                metadata={"recipient": "recipient"},
            )
            await asyncio.to_thread(sender.send_message, message)
            received = await asyncio.to_thread(recipient.get_messages)
            assert received[0].message_id == message.message_id
            assert received[0].parts[0].root.text == "Hello"
            await asyncio.to_thread(recipient.load_messages, received)
            assert registry.get_messages("recipient")[0]["content"] == "Hello"
        assert registry.list_agents() == []

    asyncio.run(run_session())


def test_mcp_discovers_and_disconnects_without_reset(monkeypatch):
    pytest.importorskip("fastmcp")
    state_module = import_module("fle.env.protocols._mcp.state")
    session = import_module("fle.env.protocols._mcp.init")
    state = state_module.FactorioMCPState()
    monkeypatch.setattr(session, "state", state)
    monkeypatch.setattr(
        state_module,
        "get_local_container_ips",
        lambda: (["127.0.0.1", "127.0.0.2"], [34197, 34198], [27000, 27001]),
    )
    active = Mock(address="127.0.0.1", tcp_port=27000)
    instance = Mock(return_value=active)
    probes = [Mock(), Mock()]
    instance.connect_to_server.side_effect = [
        (probes[0], "127.0.0.1"),
        (probes[1], "127.0.0.2"),
    ]
    monkeypatch.setattr(state_module, "FactorioInstance", instance)

    async def run_session():
        assert (await session.initialize_session()).startswith("Connected")
        assert state.available_servers[0].connected
        assert state.active_server is active
        await session.shutdown_session()
        assert not state.available_servers[0].connected
        assert state.active_server is None

    asyncio.run(run_session())
    for probe in probes:
        probe.close.assert_called_once_with()
    instance.assert_called_once_with(
        address="127.0.0.1",
        tcp_port=27000,
        all_technologies_researched=False,
        reset_on_init=False,
    )
    active.reset.assert_not_called()
    active.cleanup.assert_called_once_with()


def test_mcp_renders_png_as_tool_and_resource(monkeypatch):
    fastmcp = pytest.importorskip("fastmcp")
    protocol = import_module("fle.env.protocols._mcp")
    import_module("fle.env.protocols._mcp.__main__")
    monkeypatch.setattr(protocol, "initialize_session", AsyncMock(return_value="ok"))
    monkeypatch.setattr(protocol, "shutdown_session", AsyncMock())
    rendered = RenderedImage(Image.new("RGB", (1, 1)))
    namespace = SimpleNamespace(_render=lambda **kwargs: rendered)
    monkeypatch.setattr(
        protocol.state, "active_server", SimpleNamespace(namespace=namespace)
    )
    expected = rendered.to_base64()

    async def request_images():
        async with fastmcp.Client(protocol.mcp) as client:
            result = await client.call_tool("render", {})
            tool_image = result.content[0].model_dump(mode="json", by_alias=True)
            resource = await client.read_resource("fle://render/0/0/32")
            resource_image = resource[0].model_dump(mode="json", by_alias=True)

        assert tool_image["mimeType"] == resource_image["mimeType"] == "image/png"
        assert tool_image["data"] == resource_image["blob"] == expected

    asyncio.run(request_images())


@pytest.mark.parametrize(
    "transport, options",
    [("stdio", {}), ("sse", {"host": "127.0.0.1", "port": 3000})],
)
def test_mcp_server_keeps_stdout_for_protocol(monkeypatch, capsys, transport, options):
    pytest.importorskip("fastmcp")
    protocol = import_module("fle.env.protocols._mcp")
    run = Mock()
    monkeypatch.setattr(protocol.mcp, "run", run)
    monkeypatch.setattr(sys, "argv", ["fle.server", "--transport", transport])

    runpy.run_module("fle.server", run_name="__main__")

    run.assert_called_once_with(transport=transport, **options)
    assert capsys.readouterr().out == ""
