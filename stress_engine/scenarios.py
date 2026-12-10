"""Scenario design: turn a few scenario parameters into quarterly macro paths.

Stage 1 of the stress engine. A scenario is not a table of numbers typed in by
hand. It is a small set of parameters per macro variable (how far it moves, how
fast, and how much it recovers), and the quarterly path is *computed* from them.
That is what lets a dashboard drive the model with sliders: a slider changes a
parameter, the path is rebuilt, and later stages (PD, LGD, EL) re-run on it.

Everything here is a pure function on immutable inputs. Nothing reads or writes
files except `load_config`, and nothing is hard-coded: the seven standard
scenarios live in `scenario_presets.json` as presets.

Variables (state level, South Australia):
    cash_rate                RBA cash rate, %          shock given in bp of change
    sa_hpi_change_from_now   SA dwelling values        shock given as fraction change (-0.30 = -30%)
    sa_unemployment_rate     SA unemployment, %        shock given as the peak level
    cpi_inflation            headline CPI, % y/y       shock given as the peak level

Path shape for each variable (the "ramp"):
    quarter q, peak value P, quarters to peak n, recovery r per quarter
    move(q) = (P - start) * min(q / n, 1) * max(1 - r * max(q - n, 0), 0)
    level(q) = start + move(q)
A variable can instead give `keypoints`, an explicit [quarter, value] path,
used when a shape cannot be a single ramp (rates up first, then cut).

Then `to_sa2` spreads the state paths across SA2s using each SA2's house-price
beta and its local unemployment gap.

Quick use:
    >>> from stress_engine import scenarios as sc
    >>> cfg = sc.load_config()
    >>> paths = sc.build_paths(cfg.presets["SEVERE"], cfg.anchors)
    >>> mine = sc.customise(cfg.presets["BASE"], sa_unemployment_rate={"peak": 7.5})
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Mapping

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "scenario_presets.json")


# ----------------------------------------------------------------------------
# Variable registry: how each variable's slider value maps to a path
# ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Variable:
    name: str
    label: str
    peak_is_level: bool      # True: peak is a level (unemployment 8%). False: a change (rates +200bp).
    units_per_level: float   # shock units per 1 level unit (100 bp = 1 percentage point)
    floor: float | None      # lowest allowed level
    decimals: int            # rounding for output tables
    slider_min: float        # suggested dashboard slider range for `peak`
    slider_max: float
    slider_step: float


VARIABLES: Mapping[str, Variable] = MappingProxyType({
    "cash_rate": Variable("cash_rate", "Cash rate change (bp)", False, 100.0, 0.10, 2, -400, 400, 25),
    "sa_hpi_change_from_now": Variable("sa_hpi_change_from_now", "SA house prices, change from now", False,
                                       1.0, -0.95, 4, -0.50, 0.20, 0.01),
    "sa_unemployment_rate": Variable("sa_unemployment_rate", "SA unemployment peak (%)", True, 1.0, 0.0, 2,
                                     3.0, 14.0, 0.1),
    "cpi_inflation": Variable("cpi_inflation", "CPI inflation peak (% y/y)", True, 1.0, -2.0, 2, -1.0, 12.0, 0.1),
})


# ----------------------------------------------------------------------------
# Scenario specification (immutable, so a dashboard can never corrupt a preset)
# ----------------------------------------------------------------------------
@dataclass(frozen=True)
class PathSpec:
    peak: float
    quarters_to_peak: int
    recovery_per_quarter: float = 0.0
    keypoints: tuple[tuple[int, float], ...] | None = None

    def __post_init__(self):
        if self.quarters_to_peak < 1:
            raise ValueError("quarters_to_peak must be at least 1")
        if not 0 <= self.recovery_per_quarter <= 1:
            raise ValueError("recovery_per_quarter must be between 0 and 1")
        if self.keypoints is not None:
            qs = [q for q, _ in self.keypoints]
            if qs != sorted(qs) or len(set(qs)) != len(qs) or qs[0] < 1:
                raise ValueError("keypoint quarters must be increasing and start at 1 or later")


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    name: str
    description: str
    paths: Mapping[str, PathSpec] = field(default_factory=dict)

    def __post_init__(self):
        unknown = set(self.paths) - set(VARIABLES)
        if unknown:
            raise ValueError(f"unknown variables: {sorted(unknown)}")
        object.__setattr__(self, "paths", MappingProxyType(dict(self.paths)))


@dataclass(frozen=True)
class Anchors:
    """Where every path starts (today's values) and the projection calendar."""
    as_of: str
    first_period: str            # label of quarter 1, e.g. "2027Q1"
    horizon_quarters: int
    start: Mapping[str, float]   # starting level per variable

    def __post_init__(self):
        object.__setattr__(self, "start", MappingProxyType(dict(self.start)))


@dataclass(frozen=True)
class Config:
    anchors: Anchors
    presets: Mapping[str, Scenario]


# ----------------------------------------------------------------------------
# Loading and building specs from plain dicts (JSON, dashboard state)
# ----------------------------------------------------------------------------
def path_from_dict(d: Mapping) -> PathSpec:
    kp = d.get("keypoints")
    return PathSpec(peak=float(d["peak"]), quarters_to_peak=int(d["quarters_to_peak"]),
                    recovery_per_quarter=float(d.get("recovery_per_quarter", 0.0)),
                    keypoints=tuple((int(q), float(v)) for q, v in kp) if kp else None)


def scenario_from_dict(d: Mapping) -> Scenario:
    return Scenario(d["scenario_id"], d.get("name", d["scenario_id"]), d.get("description", ""),
                    {k: path_from_dict(v) for k, v in d["paths"].items()})


def scenario_to_dict(s: Scenario) -> dict:
    """Inverse of scenario_from_dict: what a dashboard would save or send."""
    out = {"scenario_id": s.scenario_id, "name": s.name, "description": s.description, "paths": {}}
    for k, p in s.paths.items():
        d = {"peak": p.peak, "quarters_to_peak": p.quarters_to_peak, "recovery_per_quarter": p.recovery_per_quarter}
        if p.keypoints:
            d["keypoints"] = [list(x) for x in p.keypoints]
        out["paths"][k] = d
    return out


def config_from_dict(d: Mapping) -> Config:
    a = d["anchors"]
    anchors = Anchors(a["as_of"], a["first_period"], int(a["horizon_quarters"]),
                      {k: float(a[k]) for k in VARIABLES})
    presets = {p["scenario_id"]: scenario_from_dict(p) for p in d["presets"]}
    return Config(anchors, MappingProxyType(presets))


def load_config(path: str = DEFAULT_CONFIG) -> Config:
    with open(path, encoding="utf-8") as f:
        return config_from_dict(json.load(f))


def with_anchors(anchors: Anchors, **start) -> Anchors:
    """Same calendar, different starting levels (e.g. a newer cash rate)."""
    return replace(anchors, start={**anchors.start, **start})


# ----------------------------------------------------------------------------
# Dashboard hooks: change a scenario without touching the original
# ----------------------------------------------------------------------------
def customise(base: Scenario, scenario_id: str | None = None, name: str | None = None,
              description: str | None = None, **changes: Mapping) -> Scenario:
    """Return a copy of `base` with some path parameters changed.

    customise(BASE, sa_unemployment_rate={"peak": 7.5, "quarters_to_peak": 4})
    Setting `peak` or `quarters_to_peak` drops keypoints for that variable so the
    slider value is what drives the path.
    """
    paths = dict(base.paths)
    for var, ch in changes.items():
        if var not in VARIABLES:
            raise ValueError(f"unknown variable {var}")
        kw = dict(ch)
        if var not in paths and "peak" not in kw:
            raise ValueError(f"{var} is not in {base.scenario_id}; give its peak")
        old = paths.get(var, PathSpec(peak=kw.get("peak", 0.0), quarters_to_peak=4))
        if ("peak" in kw or "quarters_to_peak" in kw) and "keypoints" not in kw:
            kw["keypoints"] = None
        if "keypoints" in kw and kw["keypoints"] is not None:
            kw["keypoints"] = tuple((int(q), float(v)) for q, v in kw["keypoints"])
        paths[var] = replace(old, **kw)
    return Scenario(scenario_id or f"{base.scenario_id}_CUSTOM", name or f"{base.name} (custom)",
                    description if description is not None else base.description, paths)


# ----------------------------------------------------------------------------
# The path engine (pure functions)
# ----------------------------------------------------------------------------
def period_labels(first_period: str, n: int) -> list[str]:
    y, q = int(first_period[:4]), int(first_period[-1])
    k0 = y * 4 + q - 1
    return [f"{(k0 + i) // 4}Q{(k0 + i) % 4 + 1}" for i in range(n)]


def variable_path(var: str, spec: PathSpec, start: float, horizon: int) -> np.ndarray:
    """Unrounded level of one variable for quarters 1..horizon."""
    v = VARIABLES[var]
    q = np.arange(1, horizon + 1, dtype=float)
    if spec.keypoints:
        xs = [0.0] + [float(k) for k, _ in spec.keypoints]
        ys = [0.0] + [(val - start) if v.peak_is_level else val for _, val in spec.keypoints]
        move = np.interp(q, xs, ys)          # flat after the last keypoint
    else:
        shock = (spec.peak - start) if v.peak_is_level else spec.peak
        n = spec.quarters_to_peak
        ramp = np.minimum(q / n, 1.0)
        recovery = np.maximum(1 - spec.recovery_per_quarter * np.maximum(q - n, 0), 0.0)
        move = shock * ramp * recovery
    level = start + move / v.units_per_level
    if v.floor is not None:
        level = np.maximum(level, v.floor)
    return level


def _round(x: np.ndarray, decimals: int) -> np.ndarray:
    # Python's round() rounds the exact binary value (-0.01875 -> -0.0187); numpy's
    # scale-and-round can land the other way. Python's matches the original tables.
    return np.array([round(float(v), decimals) for v in x])


def build_paths(scenario: Scenario, anchors: Anchors, horizon: int | None = None,
                rounded: bool = True) -> pd.DataFrame:
    """State-level quarterly paths for one scenario: one row per quarter.

    Variables the scenario does not specify stay flat at their anchor.
    """
    h = horizon or anchors.horizon_quarters
    out = {"scenario_id": [scenario.scenario_id] * h, "quarter": np.arange(1, h + 1),
           "period": period_labels(anchors.first_period, h)}
    for var, v in VARIABLES.items():
        start = anchors.start[var]
        if var in scenario.paths:
            lvl = variable_path(var, scenario.paths[var], start, h)
        else:
            lvl = np.full(h, start, dtype=float)
        out[var] = _round(lvl, v.decimals) if rounded else lvl
    return pd.DataFrame(out)


def build_all(scenarios: Mapping[str, Scenario] | list[Scenario], anchors: Anchors, **kw) -> pd.DataFrame:
    items = scenarios.values() if isinstance(scenarios, Mapping) else scenarios
    return pd.concat([build_paths(s, anchors, **kw) for s in items], ignore_index=True)


def blend(base_paths: pd.DataFrame, stress_paths: pd.DataFrame, severity: float,
          scenario_id: str | None = None) -> pd.DataFrame:
    """Severity dial: base + severity x (stress - base), quarter by quarter.

    severity 0 = baseline, 1 = the stress scenario, 1.5 = half as bad again.
    Floors are re-applied so a blended path cannot go below them.
    """
    b = base_paths.set_index("quarter")
    s = stress_paths.set_index("quarter")
    out = s.copy()
    for var, v in VARIABLES.items():
        lvl = b[var] + severity * (s[var] - b[var])
        if v.floor is not None:
            lvl = lvl.clip(lower=v.floor)
        out[var] = lvl.round(v.decimals)
    out["scenario_id"] = scenario_id or f"{s.scenario_id.iloc[0]}_x{severity:g}"
    return out.reset_index()[base_paths.columns]


def summary(scenario: Scenario, anchors: Anchors) -> dict:
    """One row for the `scenarios` table: the headline shock sizes.

    quarters_to_peak is the house-price trough quarter, which the maps and
    the static stress in validate.py use as the 'worst point'.
    """
    p = scenario.paths
    a = anchors.start
    return {"scenario_id": scenario.scenario_id, "name": scenario.name, "description": scenario.description,
            "peak_cash_rate_change_bp": p["cash_rate"].peak if "cash_rate" in p else 0.0,
            "peak_sa_hpi_change": p["sa_hpi_change_from_now"].peak if "sa_hpi_change_from_now" in p else 0.0,
            "peak_sa_unemployment_rate": p["sa_unemployment_rate"].peak if "sa_unemployment_rate" in p
            else a["sa_unemployment_rate"],
            "quarters_to_peak": p["sa_hpi_change_from_now"].quarters_to_peak if "sa_hpi_change_from_now" in p
            else anchors.horizon_quarters}


# ----------------------------------------------------------------------------
# State -> SA2
# ----------------------------------------------------------------------------
def to_sa2(state_paths: pd.DataFrame, sa2_areas: pd.DataFrame, anchors: Anchors) -> pd.DataFrame:
    """Spread state paths across SA2s.

    House prices: SA2 change = state change x SA2 hpi_beta (beta > 1 falls harder).
    Unemployment: each SA2 keeps its gap to the state rate today, and the gap
    widens in proportion as the state rate rises (weak areas get hit harder).
    Cash rate and CPI are national, so they are not repeated per SA2.
    """
    u0 = anchors.start["sa_unemployment_rate"]
    a = sa2_areas[["sa2_code", "hpi_beta", "unemployment_rate_now"]]
    g = state_paths[["scenario_id", "quarter", "sa_hpi_change_from_now", "sa_unemployment_rate"]].merge(a, how="cross")
    return pd.DataFrame({
        "scenario_id": g.scenario_id, "quarter": g.quarter, "sa2_code": g.sa2_code,
        "sa2_hpi_change_from_now": (g.sa_hpi_change_from_now * g.hpi_beta).round(4),
        "sa2_unemployment_rate": (g.sa_unemployment_rate + (g.unemployment_rate_now - u0)
                                  * (g.sa_unemployment_rate / u0)).round(2),
    })


# ----------------------------------------------------------------------------
# Plausibility checks (warnings, never errors: a user may want an extreme test)
# ----------------------------------------------------------------------------
def check(paths: pd.DataFrame) -> list[str]:
    """Flag paths that are outside Australian experience or internally odd."""
    w = []
    sid = paths.scenario_id.iloc[0]
    u, h, c, i = (paths.sa_unemployment_rate, paths.sa_hpi_change_from_now, paths.cash_rate, paths.cpi_inflation)
    if u.max() > 11.5:
        w.append(f"{sid}: unemployment peaks at {u.max():.1f}%, above the early-1990s recession peak (~11%).")
    if h.min() < -0.40:
        w.append(f"{sid}: house prices fall {-h.min():.0%}, beyond APRA's 2024-25 severe test (-40%).")
    if c.min() <= VARIABLES["cash_rate"].floor + 1e-9:
        w.append(f"{sid}: cash rate hits its {VARIABLES['cash_rate'].floor}% floor; policy cannot cut further.")
    q_u = int(np.argmax(u.values))
    if u.max() >= 7.0 and c.iloc[q_u] > c.iloc[0] + 0.5 and i.iloc[q_u] < 4.0:
        w.append(f"{sid}: rates are well up at the unemployment peak with inflation low; "
                 "the RBA would usually be cutting. Check the story.")
    if (u.max() - u.iloc[0]) > 2 and h.min() > -0.05:
        w.append(f"{sid}: unemployment rises over 2 points but house prices barely fall; usually they move together.")
    return w


# ----------------------------------------------------------------------------
# CLI: print or export the preset paths
# ----------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Build quarterly scenario paths from the presets.")
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--scenario", action="append", help="preset id (repeatable); default all")
    ap.add_argument("--csv", help="write the state paths to this CSV")
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    ids = a.scenario or list(cfg.presets)
    paths = build_all([cfg.presets[i] for i in ids], cfg.anchors)
    if a.csv:
        paths.to_csv(a.csv, index=False)
        print("wrote", a.csv)
    with pd.option_context("display.width", 140, "display.max_rows", 200):
        print(paths.to_string(index=False))
    for i in ids:
        for msg in check(paths[paths.scenario_id == i].reset_index(drop=True)):
            print("note:", msg)


if __name__ == "__main__":
    main()
