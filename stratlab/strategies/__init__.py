"""Strategy registry with parameter schemas.

A strategy is a function `f(data, **params) -> list[int]` returning one target position
(-1, 0, +1) per bar, computed from information available at that bar's close. The engine
fills it at the next bar's open.
"""
import itertools
from dataclasses import dataclass
from typing import Callable, Dict, List

REGISTRY = {}


@dataclass
class Strategy:
    name: str
    family: str
    title: str
    description: str
    params: Dict[str, dict]
    grid: Dict[str, list]
    func: Callable

    @property
    def defaults(self):
        return {k: v["default"] for k, v in self.params.items()}

    def signals(self, data, params=None):
        return self.func(data, **validate_params(self, params))

    def describe(self):
        return {"name": self.name, "family": self.family, "title": self.title,
                "description": self.description, "params": self.params, "defaults": self.defaults,
                "grid": self.grid}


def register(name, family, title, params, grid):
    def deco(fn):
        REGISTRY[name] = Strategy(name, family, title, (fn.__doc__ or "").strip(), params, grid, fn)
        return fn
    return deco


def get(name):
    if name not in REGISTRY:
        raise KeyError("unknown strategy %r (available: %s)" % (name, ", ".join(sorted(REGISTRY))))
    return REGISTRY[name]


def names():
    return list(REGISTRY)


def validate_params(strategy, params):
    """Return defaults overlaid with `params`, type-checked and range-checked."""
    params = dict(params or {})
    unknown = set(params) - set(strategy.params)
    if unknown:
        raise ValueError("unknown parameter(s) for %s: %s" % (strategy.name, ", ".join(sorted(unknown))))
    out = strategy.defaults
    for k, v in params.items():
        spec = strategy.params[k]
        t = spec["type"]
        if t == "bool":
            if not isinstance(v, bool):
                raise ValueError("%s must be true or false" % k)
        else:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError("%s must be a number" % k)
            if t == "int":
                if v != int(v):
                    raise ValueError("%s must be an integer" % k)
                v = int(v)
            else:
                v = float(v)
            if v != v or v in (float("inf"), float("-inf")):
                raise ValueError("%s must be finite" % k)
            if v < spec["min"] or v > spec["max"]:
                raise ValueError("%s must be between %s and %s" % (k, spec["min"], spec["max"]))
        out[k] = v
    return out


def expand_grid(strategy, grid=None, max_size=500):
    """Cartesian product of the grid (default: the strategy's own). Invalid combos are kept for the caller to skip."""
    grid = grid or strategy.grid
    for k, vals in grid.items():
        if k not in strategy.params:
            raise ValueError("grid key %r is not a parameter of %s" % (k, strategy.name))
        if not isinstance(vals, list) or not vals:
            raise ValueError("grid values for %r must be a non-empty list" % k)
    size = 1
    for vals in grid.values():
        size *= len(vals)
    if size > max_size:
        raise ValueError("grid has %d combinations; the limit is %d" % (size, max_size))
    keys = list(grid)
    return [dict(zip(keys, combo)) for combo in itertools.product(*(grid[k] for k in keys))]


from . import builtin  # noqa: E402,F401  (registers the strategies)
