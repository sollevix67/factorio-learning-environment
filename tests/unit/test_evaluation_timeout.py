from threading import Event, Lock
from types import SimpleNamespace

import pytest

from fle.env.instance import EvaluationTimeout, FactorioInstance, _EvaluationRCONClient


def make_instance(evaluate):
    instance = FactorioInstance.__new__(FactorioInstance)
    instance._evaluation_lock = Lock()
    instance.rcon_client = _EvaluationRCONClient(
        "127.0.0.1", 27000, "unused", connect_on_init=False
    )
    instance.namespaces = [SimpleNamespace(eval_with_timeout=evaluate)]
    return instance


def test_timeout_interrupts_python_loop_and_retires_instance():
    stopped = Event()

    def evaluate(_code):
        try:
            while True:
                pass
        finally:
            stopped.set()

    instance = make_instance(evaluate)
    with pytest.raises(EvaluationTimeout, match="timed out"):
        instance.eval_with_error("pass", timeout=0.25)
    assert stopped.wait(1)
    with pytest.raises(EvaluationTimeout, match="expired"):
        instance.eval_with_error("pass")


def test_timeout_revokes_rcon_while_action_is_blocked():
    resume = Event()
    refused = Event()

    def evaluate(_code):
        try:
            resume.wait(5)
        finally:
            with pytest.raises(EvaluationTimeout):
                instance.rcon_client.send_command("/players")
            refused.set()

    instance = make_instance(evaluate)
    try:
        with pytest.raises(EvaluationTimeout, match="timed out"):
            instance.eval("pass", timeout=0.25, raise_timeout=True)
        with pytest.raises(EvaluationTimeout, match="expired"):
            instance.rcon_client.connect()
        instance.cleanup()
    finally:
        resume.set()
    assert refused.wait(1)
