from contextlib import suppress
from math import ceil
from time import monotonic, sleep
import threading

from fle.env.tools import Tool


class Sleep(Tool):
    # Thread-local storage for tracking accumulated sleep durations per step
    _local = threading.local()

    def __init__(self, connection, game_state):
        super().__init__(connection, game_state)

    @classmethod
    def reset_step_sleep_duration(cls):
        """Reset the accumulated sleep duration for a new step. Call before each step."""
        cls._local.step_sleep_duration = 0.0

    @classmethod
    def get_step_sleep_duration(cls) -> float:
        """Get the accumulated sleep duration for the current step in seconds."""
        return getattr(cls._local, "step_sleep_duration", 0.0)

    @classmethod
    def _add_sleep_duration(cls, duration: float):
        """Add to the accumulated sleep duration for the current step."""
        if not hasattr(cls._local, "step_sleep_duration"):
            cls._local.step_sleep_duration = 0.0
        cls._local.step_sleep_duration += duration

    def __call__(self, seconds: int) -> bool:
        """Wait for the requested number of in-game seconds."""
        ticks = ceil(seconds * 60)
        if ticks <= 0:
            return True

        started = monotonic()
        expected = ticks / 60 / self.game_state.instance.get_speed()
        deadline = started + max(expected + 5.0, expected * 3)
        client = self.connection.rcon_client
        action_deadline = getattr(client, "action_deadline", None)
        if action_deadline is not None:
            deadline = min(deadline, action_deadline)
        connection = client.rcon_socket
        previous_timeout = connection.gettimeout() if connection is not None else None

        def check_tick(*args):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError(f"Factorio did not advance {ticks} ticks during sleep")
            if connection is not None:
                connection.settimeout(
                    min(remaining, previous_timeout) if previous_timeout else remaining
                )
            result, _ = self.execute(*args)
            return result

        try:
            start_tick = check_tick()
            if type(start_tick) is not int:
                raise RuntimeError(f"Could not read Factorio tick: {start_tick}")

            sleep(min(expected, max(0.0, deadline - monotonic())))

            while True:
                finished = check_tick(start_tick, ticks)
                if finished is True:
                    return True
                if finished is not False:
                    raise RuntimeError(f"Could not check Factorio tick: {finished}")
                sleep(min(0.05, max(0.0, deadline - monotonic())))
        finally:
            if connection is not None:
                with suppress(OSError):
                    connection.settimeout(previous_timeout)
            self._add_sleep_duration(monotonic() - started)
