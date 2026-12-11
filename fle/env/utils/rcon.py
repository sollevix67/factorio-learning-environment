import os
import re
from glob import glob
from itertools import chain
from pathlib import Path
from typing import List

from timeit import default_timer as timer

# Suppress SyntaxWarning from slpp on Python 3.12+
import warnings

warnings.filterwarnings("ignore", category=SyntaxWarning, module="slpp")
from slpp import SLPP


def _load_script(filename):
    with open(filename, "r", encoding="utf-8") as file:
        script_string = file.read()
        pruned = Path(filename).name[:-4]
        return pruned, script_string


def _load_scripts(scripts):
    script_dict = {}
    for filename in scripts:
        pruned, script_string = _load_script(filename)
        script_dict[pruned] = script_string
    return script_dict


def _get_mods_dir():
    override = os.environ.get("FLE_MODS_DIR")
    if override:
        return override
    path = os.path.dirname(Path(os.path.dirname(os.path.realpath(__file__))))
    return path + "/mods"


def _get_dir(name="tools"):
    override = os.environ.get(f"FLE_{name.upper()}_DIR")
    if override:
        return override
    path = os.path.dirname(Path(os.path.dirname(os.path.realpath(__file__))))
    return path + f"/{name}"


def _get_tool_names(name="tools") -> List[str]:
    tool_dir = _get_dir(name)
    lua_files = []

    # Walk through all directories
    for dirpath, _, filenames in os.walk(tool_dir):
        # Skip processing files if this is a valid tool directory
        if dirpath == tool_dir:
            continue

        # First check if this is a valid tool directory
        server_file = os.path.join(dirpath, "server.lua")
        client_file = os.path.join(dirpath, "client.py")

        if os.path.isfile(server_file) and os.path.isfile(client_file):
            # If valid, collect all .lua files in this directory
            for filename in filenames:
                if filename.endswith(".lua"):
                    # Get the relative path from tool_dir
                    full_path = os.path.join(dirpath, filename)
                    lua_files.append(full_path)

    return lua_files


def _get_lib_names():
    init_dir = _get_mods_dir()
    return list(
        chain.from_iterable(
            glob(os.path.join(x[0], "*.lua")) for x in os.walk(init_dir)
        )
    )


def _load_mods(filename):
    inits = _get_lib_names()
    try:
        init = [init for init in inits if init.endswith(filename + ".lua")][0]
        name, script = _load_script(init)
        return script
    except IndexError:
        raise ValueError(f"No init found with the name {filename}")


def _load_initialisation_scripts():
    return _load_scripts(_get_lib_names())


def _remove_numerical_keys(dictionary):
    pruned = {}
    if not isinstance(dictionary, dict):
        return dictionary
    parts = []
    for key, value in dictionary.items():
        if isinstance(key, int):
            if isinstance(value, dict):
                parts.append(_remove_numerical_keys(value))
            elif isinstance(value, str):
                parts.append(value.replace("!!", '"').strip())
            else:
                parts.append(value)
        else:
            pruned[key] = value

    if parts:
        pruned = parts
    return pruned


def _lua2python(command, response, *parameters, trace=False, start=0):
    if not response:
        return None, timer() - start
    try:
        payload = response.strip()
        if not (payload.startswith("{") and payload.endswith("}")):
            payload = re.sub(r"\[string[^\]]*\]", "", response.rsplit("\n", 1)[-1])
        output = SLPP().decode(payload)
        if isinstance(output, dict) and "b" in output:
            output["b"] = _remove_numerical_keys(output["b"])
        return output, timer() - start
    except Exception as error:
        if trace:
            print(f"Parsing error for {command}: {error}")
        return None, timer() - start
