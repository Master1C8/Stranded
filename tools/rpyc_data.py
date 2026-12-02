"""Read the pinned game's compiled script data without importing Ren'Py."""
from collections import defaultdict
from functools import lru_cache
import io
import pickle
import pickletools
import struct
import zlib


class Record:
    def __new__(cls, *args, **kwargs):
        obj = super().__new__(cls)
        obj.args = args
        return obj

    def __init__(self, *args, **kwargs):
        pass

    def __setstate__(self, state):
        self.state = state
        if isinstance(state, dict):
            self.__dict__.update(state)
        elif isinstance(state, tuple) and len(state) == 2 and isinstance(state[1], dict):
            self.__dict__.update(state[0] or {})
            self.__dict__.update(state[1])


class Expression(str):
    def __new__(cls, value, *location):
        obj = super().__new__(cls, value)
        obj.location = location
        return obj


@lru_cache(maxsize=None)
def inert_class(module, name):
    base = dict(RevertableDict=dict, RevertableList=list, RevertableSet=set).get(name, Record)
    return type(name, (base,), {"origin": module})


class DataReader(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) == ("collections", "defaultdict"):
            return defaultdict
        if module == "builtins" and name in {"list", "set", "dict", "frozenset", "tuple"}:
            return {"list": list, "set": set, "dict": dict, "frozenset": frozenset, "tuple": tuple}[name]
        if module in {"renpy.astsupport", "renpy.ast"} and name == "PyExpr":
            return Expression
        if module.startswith("renpy.") or (module == "store" or module.startswith("store.")):
            return inert_class(module, name)
        raise pickle.UnpicklingError(f"Unexpected compiled symbol {module}.{name}")


def read_pickle(data):
    if any(op.name in {"EXT1", "EXT2", "EXT4", "PERSID", "BINPERSID"} for op, _, _ in pickletools.genops(data)):
        raise ValueError("External pickle references are forbidden")
    return DataReader(io.BytesIO(data)).load()


def read_script(data, slot=2):
    if not data.startswith(b"RENPY RPC2"):
        raise ValueError("Unexpected compiled script format")
    for pos in range(10, 46, 12):
        entry, offset, size = struct.unpack_from("<III", data, pos)
        if entry == slot and offset >= 46 and size and offset + size <= len(data) - 16:
            return read_pickle(zlib.decompress(data[offset : offset + size]))
    raise ValueError(f"Missing compiled script slot {slot}")


def read_rpa(data):
    magic, offset, key = data.split(b"\n", 1)[0].split()
    if magic != b"RPA-3.0":
        raise ValueError("Unexpected asset archive format")
    offset, key = int(offset, 16), int(key, 16)
    entries = read_pickle(zlib.decompress(data[offset:]))
    result = {}
    for path, chunks in entries.items():
        start, size, prefix = chunks[0]
        start, size = start ^ key, size ^ key
        if len(chunks) != 1 or not 0 <= start <= start + size <= offset:
            raise ValueError(f"Unexpected asset archive range {path}")
        result[path] = prefix + data[start : start + size]
    return result


def walk(root):
    pending = [root]
    seen = set()
    while pending:
        obj = pending.pop()
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        if isinstance(obj, Record):
            yield obj
            pending.extend(reversed(list(vars(obj).values())))
        elif isinstance(obj, dict):
            pending.extend(reversed(list(obj.values())))
        elif isinstance(obj, (list, tuple)):
            pending.extend(reversed(obj))
