"""Expected loss and a simple capital view along a scenario path.

Stage 4 of the stress engine. It adds no new model: it combines the three
pieces built in Stages 2 and 3, for every loan in every quarter,

    EL = P(default in that quarter) x EAD x LGD
         (Stage 2:  default_in_q)   (Stage 3)

then answers three questions:

1. How big is the hit?            12-quarter EL in dollars and as a loss rate
                                  (EL / starting balance), quarter by quarter.
2. Where is it concentrated?      EL share vs balance share by segment
                                  (first home buyer, LVR band, investor, ...),
                                  by SA2 and rolled up to SA4.
3. Why did it change?             The move from BASE to a stress scenario split
                                  exactly into a PD effect, an EAD effect and an
                                  LGD effect (Shapley decomposition).

and one more for the capital view:

4. Can the capital take it?       Risk-weighted assets from APRA's IRB formula
                                  for mortgages (simplified), a starting CET1
                                  ratio, losses taken off capital quarter by
                                  quarter: the CET1 ratio path and its trough
                                  against the buffer and the minimum.

Expected loss vs capital, in one line: provisions are meant to cover the loss you
EXPECT; capital covers the UNEXPECTED loss on top, up to a 1-in-1,000-year bad
outcome. A stress scenario is one specific bad outcome: its expected loss is
taken off capital, while the worse risk profile also raises the capital needed
(risk-weighted assets go up). Both squeeze the ratio.

Quick use:
    >>> from stress_engine import scenarios as sc, pd_model as pdm, lgd_ead as le, expected_loss as el
    >>> book, areas = pdm.load_book("output/sa_mortgages.sqlite")
    >>> cfg = sc.load_config()
    >>> pd_model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
    >>> ead, lgd = le.SimpleEAD.from_config(), le.CollateralLGD.from_config()
    >>> setup = el.Setup.build(book, areas, cfg.anchors, pd_model, ead, lgd)
    >>> base, severe = setup.run(cfg.presets["BASE"]), setup.run(cfg.presets["SEVERE"])
    >>> el.headline({"BASE": base, "SEVERE": severe})
    >>> el.attribution(base, severe)
    >>> el.by_segment(severe, "first_home_buyer")
    >>> severe.capital              # RWA, capital and CET1 ratio per quarter
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import sys
from dataclasses import dataclass, field, replace
from statistics import NormalDist
from typing import Mapping

import numpy as np
import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from stress_engine import lgd_ead as le  # noqa: E402
from stress_engine import pd_model as pdm  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_EL_CONFIG = os.path.join(HERE, "el_capital_config.json")

_N = NormalDist()
_cdf = np.frompyfunc(_N.cdf, 1, 1)
_inv = np.frompyfunc(_N.inv_cdf, 1, 1)


def load_config(path: str = DEFAULT_EL_CONFIG) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _clean(d: Mapping) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


# ----------------------------------------------------------------------------
# 1. Expected loss per loan-quarter
# ----------------------------------------------------------------------------
def add_expected_loss(f: pd.DataFrame) -> pd.DataFrame:
    """EL columns on a Stage 3 loan-quarter table (needs default_in_q, ead, lgd_gross, lgd_net).

    default_in_q is unconditional: the chance the loan survives to the start of
    the quarter AND defaults in it. So EL adds up across quarters without
    double counting: a loan can only default once.
    """
    f = f.copy()
    f["defaulted_ead"] = f.default_in_q * f.ead
    f["el_gross"] = f.defaulted_ead * f.lgd_gross
    f["el_net"] = f.defaulted_ead * f.lgd_net
    f["protection_recovery"] = f.el_gross - f.el_net     # paid by LMI insurers and the HGS guarantee
    return f


# ----------------------------------------------------------------------------
# 4. Capital view: IRB risk weights for residential mortgages (simplified APS 113)
# ----------------------------------------------------------------------------
@dataclass
class CapitalSettings:
    asset_correlation: float = 0.15
    confidence: float = 0.999
    rw_multiplier: Mapping = field(default_factory=lambda: {"owner_occupier_pi": 1.4, "other": 1.7})
    rw_floor: float = 0.05
    scaling_factor: float = 1.1
    pd_floor: float = 0.0005
    lgd_floor: float = 0.10
    lmi_lgd_reduction: float = 0.20
    pit_weight: float = 0.25
    redraw_ccf: float = 0.75
    starting_cet1_ratio: float = 0.11
    buffer_floor_ratio: float = 0.0925
    minimum_ratio: float = 0.045
    pre_provision_profit_rate_pa: float = 0.0
    pay_out_above_start: bool = False
    tax_rate: float = 0.0
    payout_lock_quarters: int = 4

    @classmethod
    def from_config(cls, path: str = DEFAULT_EL_CONFIG, **overrides) -> "CapitalSettings":
        return cls(**{**_clean(load_config(path)["capital"]), **overrides})


def irb_k(pd_12m, lgd, R: float = 0.15, confidence: float = 0.999) -> np.ndarray:
    """Basel/APRA capital requirement per $1 of exposure for a retail mortgage.

        K = LGD x [ N( (G(PD) + sqrt(R) x G(0.999)) / sqrt(1 - R) ) - PD ]

    N is the standard normal CDF, G its inverse. The bracket is the PD in a
    1-in-1,000 bad year (the 'stressed PD' under a one-factor model) minus the
    PD already expected, so K is the UNEXPECTED loss only. Retail has no
    maturity adjustment.
    """
    p = np.asarray(pd_12m, dtype=float)
    g = _inv(p).astype(float)
    stressed = _cdf((g + math.sqrt(R) * _N.inv_cdf(confidence)) / math.sqrt(1 - R)).astype(float)
    return np.asarray(lgd, dtype=float) * (stressed - p)


def risk_weights(f: pd.DataFrame, s: CapitalSettings, pd_today_q: pd.Series,
                 lgd_today: pd.Series | None = None) -> pd.DataFrame:
    """Risk weight per loan-quarter, with every step as a column.

    Needs the Stage 3 table plus loan_purpose and repayment_type, each loan's
    quarterly PD today (`pd_today_q`) and gross LGD today (`lgd_today`), both
    indexed by loan_id. `pit_weight` blends today's values with the scenario's.
    """
    pit = 1 - (1 - f.pd_q.to_numpy()) ** 4                               # scenario PD, annualised
    ttc = 1 - (1 - f.loan_id.map(pd_today_q).to_numpy(dtype=float)) ** 4  # today's PD, held
    pd_irb = np.clip(s.pit_weight * pit + (1 - s.pit_weight) * ttc, s.pd_floor, 0.9999)
    lmi_cut = (f.lmi_insured.to_numpy() == 1) & (f.lvr_at_origination.to_numpy() > 0.80)
    lgd_now = f.lgd_gross.to_numpy() if lgd_today is None else f.loan_id.map(lgd_today).to_numpy(dtype=float)
    lgd_blend = s.pit_weight * f.lgd_gross.to_numpy() + (1 - s.pit_weight) * lgd_now
    lgd_irb = np.maximum(lgd_blend * np.where(lmi_cut, 1 - s.lmi_lgd_reduction, 1.0), s.lgd_floor)
    k = irb_k(pd_irb, lgd_irb, s.asset_correlation, s.confidence)
    oo_pi = (f.loan_purpose.to_numpy() == "Owner-occupier") & (f.repayment_type.to_numpy() == "Principal and interest")
    mult = np.where(oo_pi, s.rw_multiplier["owner_occupier_pi"], s.rw_multiplier["other"])
    rw = np.maximum(k * 12.5 * mult, s.rw_floor)
    exposure = f.balance.to_numpy() + s.redraw_ccf * f.redraw_available.to_numpy()
    alive = f.survival.to_numpy() + f.default_in_q.to_numpy()          # performing at the START of the quarter (safe if pd_q = 1)
    return pd.DataFrame({"pd_irb": pd_irb, "lgd_irb": lgd_irb, "k": k, "risk_weight": rw,
                         "irb_exposure": exposure, "expected_rwa": alive * exposure * rw * s.scaling_factor},
                        index=f.index)


def capital_path(f: pd.DataFrame, s: CapitalSettings, starting_rwa: float, protection: str = "net") -> pd.DataFrame:
    """CET1 ratio each quarter: (starting capital + cumulative after-tax profit after losses) / RWA.

    Tax (`tax_rate`) is charged on each quarter's profit after credit losses; a loss is carried
    forward against later profit and earns no tax credit.

    With `pay_out_above_start`, the bank manages to its starting ratio: capital above it is paid out
    (dividends or buybacks) each quarter, EXCEPT in a quarter with an after-tax loss, or while the
    ratio is below the starting ratio, or within `payout_lock_quarters` quarters of last being below
    it. So nothing is paid out through a stress; surplus is released only once the ratio has held at
    the start level for that long. Without it every dollar of profit is retained and the ratio drifts
    up over time."""
    cet1_0 = s.starting_cet1_ratio * starting_rwa
    g = f.groupby("quarter")
    out = pd.DataFrame({
        "rwa": g.expected_rwa.sum(),
        "performing_balance": g.apply(lambda x: ((x.survival + x.default_in_q) * x.balance).sum(), include_groups=False),
        "el": g[f"el_{protection}"].sum(),
    }).reset_index()
    out["profit"] = out.performing_balance * s.pre_provision_profit_rate_pa / 4
    # Tax on profit after credit losses. A loss-making quarter pays no tax and its loss is carried
    # forward against later profit; no tax credit is booked (APRA deducts deferred tax assets from CET1).
    tax, carried = [], 0.0
    for pre in (out.profit - out.el):
        taxable = pre - carried
        tax.append(s.tax_rate * max(0.0, taxable))
        carried = max(0.0, -taxable)
    out["tax"] = tax
    after_tax = out.profit - out.el - out.tax
    if s.pay_out_above_start:
        cet1, kept, paid, below = cet1_0, [], [], []
        for net, rwa in zip(after_tax, out.rwa):
            cet1 += net
            below.append(cet1 < s.starting_cet1_ratio * rwa - 1e-6)
            locked = net <= 0 or any(below[-(s.payout_lock_quarters + 1):])
            d = 0.0 if locked else max(0.0, cet1 - s.starting_cet1_ratio * rwa)
            cet1 -= d
            kept.append(cet1)
            paid.append(d)
        out["cet1"], out["dividends"] = kept, paid
    else:
        out["cet1"] = cet1_0 + after_tax.cumsum()
        out["dividends"] = 0.0
    out["cet1_ratio"] = out.cet1 / out.rwa
    out["rwa_change_from_start"] = out.rwa / starting_rwa - 1
    out["capital_used_by_losses"] = out.el.cumsum() / cet1_0
    start = pd.DataFrame([{"quarter": 0, "rwa": starting_rwa, "cet1": cet1_0, "cet1_ratio": s.starting_cet1_ratio,
                           "rwa_change_from_start": 0.0, "capital_used_by_losses": 0.0, "el": 0.0, "profit": 0.0,
                           "tax": 0.0, "dividends": 0.0}])
    return pd.concat([start, out], ignore_index=True)


# ----------------------------------------------------------------------------
# Running a scenario
# ----------------------------------------------------------------------------
@dataclass
class ELResult:
    scenario_id: str
    loan_quarter: pd.DataFrame     # Stage 3 columns + EL + risk-weight steps
    by_quarter: pd.DataFrame       # EL, loss rate and PD/LGD/EAD per quarter
    capital: pd.DataFrame          # quarter 0..12: RWA, CET1, CET1 ratio
    starting_balance: float        # performing balance at the start (loss-rate denominator)
    protection: str
    loss: le.LossResult


@dataclass
class Setup:
    """Everything that does not change with the scenario, computed once.

    A dashboard builds this once, then calls `run` (or `run_paths`) on every
    slider move. The starting capital is fixed here, from today's PD and the
    book today, so every scenario starts from the same CET1 dollars.
    """
    book: pd.DataFrame
    areas: pd.DataFrame
    anchors: sc.Anchors
    pd_model: object
    ead_model: object
    lgd_model: object
    capital_settings: CapitalSettings
    protection: str
    pd_today_q: pd.Series          # quarterly PD per loan if nothing changes
    lgd_today: pd.Series           # gross LGD per loan if it defaulted now
    starting_rwa: float

    @classmethod
    def build(cls, book, areas, anchors, pd_model, ead_model, lgd_model,
              capital_settings: CapitalSettings | None = None, protection: str | None = None,
              config_path: str = DEFAULT_EL_CONFIG) -> "Setup":
        cfg = load_config(config_path)
        s = capital_settings or CapitalSettings.from_config(config_path)
        protection = protection or cfg["el"]["protection"]
        today = pdm.today_drivers(book, areas, anchors)
        pd_today_q = pd.Series(np.clip(pd_model.predict(today), 0, 1), index=today.loan_id.to_numpy())
        # starting RWA: today's book under a no-change scenario, today's PD, quarter-1 LGD
        flat = sc.build_paths(pdm.NO_CHANGE, anchors, horizon=1)
        r0 = le.run_paths(book, areas, flat, sc.to_sa2(flat, areas, anchors), anchors, pd_model, ead_model, lgd_model)
        f0 = _with_static(r0.loan_quarter, book)
        f0["balance"], f0["survival"], f0["pd_q"], f0["default_in_q"] = f0.current_balance, 1.0, 0.0, 0.0
        lgd_today = pd.Series(f0.lgd_gross.to_numpy(), index=f0.loan_id.to_numpy())
        rw0 = risk_weights(f0, replace(s, pit_weight=0.0), pd_today_q, lgd_today)
        return cls(book, areas, anchors, pd_model, ead_model, lgd_model, s, protection, pd_today_q, lgd_today,
                   float(rw0.expected_rwa.sum()))

    def run_paths(self, state_paths: pd.DataFrame, sa2_paths: pd.DataFrame,
                  capital_settings: CapitalSettings | None = None) -> ELResult:
        """Dashboard entry point: built paths in, EL and capital out."""
        loss = le.run_paths(self.book, self.areas, state_paths, sa2_paths, self.anchors,
                            self.pd_model, self.ead_model, self.lgd_model)
        return self.attach(loss, capital_settings)

    def run(self, scenario: sc.Scenario, capital_settings: CapitalSettings | None = None) -> ELResult:
        sp = sc.build_paths(scenario, self.anchors)
        return self.run_paths(sp, sc.to_sa2(sp, self.areas, self.anchors), capital_settings)

    def attach(self, loss: le.LossResult, capital_settings: CapitalSettings | None = None) -> ELResult:
        """Add EL and the capital view to an existing Stage 3 result."""
        s = capital_settings or self.capital_settings
        f = add_expected_loss(_with_static(loss.loan_quarter, self.book))
        f = pd.concat([f, risk_weights(f, s, self.pd_today_q, self.lgd_today)], axis=1)
        start_bal = float(f.loc[f.quarter == f.quarter.min(), "balance"].sum())
        byq = _summarise(f, loss.scenario_id, start_bal)
        cap = capital_path(f, s, self.starting_rwa, self.protection)
        cap.insert(0, "scenario_id", loss.scenario_id)
        return ELResult(loss.scenario_id, f, byq, cap, start_bal, self.protection, loss)


def _with_static(f: pd.DataFrame, book: pd.DataFrame) -> pd.DataFrame:
    need = [c for c in ["loan_purpose", "repayment_type", "region_code", "region_name", "current_lvr",
                        "interest_rate", "rate_type"] if c not in f.columns]
    return f.merge(book[["loan_id"] + need], on="loan_id", how="left") if need else f


def _summarise(f: pd.DataFrame, scenario_id: str, start_bal: float) -> pd.DataFrame:
    g = f.groupby("quarter")
    out = pd.DataFrame({
        "expected_defaulted_ead": g.defaulted_ead.sum(),
        "el_gross": g.el_gross.sum(), "el_net": g.el_net.sum(),
        "expected_defaults": g.default_in_q.sum(),
    }).reset_index()
    out["cum_el_net"] = out.el_net.cumsum()
    out["cum_el_gross"] = out.el_gross.cumsum()
    out["loss_rate_q_net"] = out.el_net / start_bal
    out["cum_loss_rate_net"] = out.cum_el_net / start_bal
    out["cum_loss_rate_gross"] = out.cum_el_gross / start_bal
    out["lgd_net_defaulters"] = out.el_net / out.expected_defaulted_ead
    out.insert(0, "scenario_id", scenario_id)
    return out


# ----------------------------------------------------------------------------
# Reports
# ----------------------------------------------------------------------------
def headline(results: Mapping[str, ELResult]) -> pd.DataFrame:
    """One row per scenario: the 12-quarter numbers a risk committee asks for first.

    loss rate = PD x LGD x (EAD / balance), so the three columns multiply back
    to it (up to the mix of who defaults when).
    """
    rows = {}
    for sid, r in results.items():
        f, cap = r.loan_quarter, r.capital
        trough = cap.loc[cap.cet1_ratio.idxmin()]
        rows[sid] = {
            "el_net_$m": f.el_net.sum() / 1e6,
            "el_gross_$m": f.el_gross.sum() / 1e6,
            "loss_rate_net": f.el_net.sum() / r.starting_balance,
            "loss_rate_gross": f.el_gross.sum() / r.starting_balance,
            "pd_12q": f.default_in_q.groupby(f.loan_id).sum().mean(),
            "ead_per_$_balance": f.defaulted_ead.sum() / (f.default_in_q * f.balance).sum(),
            "lgd_net": f.el_net.sum() / f.defaulted_ead.sum(),
            "lmi_hgs_share_of_gross_loss": f.protection_recovery.sum() / f.el_gross.sum(),
            "rwa_peak_change": cap.rwa_change_from_start.max(),
            "cet1_trough": trough.cet1_ratio,
            "trough_quarter": int(trough.quarter),
            "capital_used_by_losses": cap.capital_used_by_losses.iloc[-1],
        }
    return pd.DataFrame(rows).T


def _segment_columns(f: pd.DataFrame, book: pd.DataFrame, areas: pd.DataFrame) -> pd.DataFrame:
    """Static segment labels per loan (one row per loan)."""
    b = book[["loan_id", "current_lvr", "first_home_buyer", "lmi_insured", "loan_purpose", "repayment_type",
              "dwelling_type", "region_name", "sa2_code"]].copy()
    b["lvr_band_today"] = pd.cut(b.current_lvr, [0, .6, .7, .8, .9, 9], right=False,
                                 labels=["<60%", "60-70%", "70-80%", "80-90%", "90%+"])
    q = pd.qcut(areas.set_index("sa2_code").maturity, 5, labels=["1 least established", "2", "3", "4",
                                                                 "5 most established"])
    b["suburb_maturity"] = b.sa2_code.map(q)
    return b


def by_segment(r: ELResult, column: str, book: pd.DataFrame | None = None,
               areas: pd.DataFrame | None = None) -> pd.DataFrame:
    """EL share vs balance share by one segment. 'Concentration' > 1 = more than its share of the loss.

    column: any column of the loan-quarter table or of the segment labels:
    lvr_band_today, suburb_maturity, first_home_buyer, lmi_insured, loan_purpose,
    repayment_type, dwelling_type, region_name (SA4), sa2_code.
    """
    f = r.loan_quarter
    if column not in f.columns:
        if book is None or areas is None:
            raise ValueError(f"'{column}' needs book and areas")
        seg = _segment_columns(f, book, areas)
        f = f.merge(seg[["loan_id", column]], on="loan_id", how="left")
    q1 = f[f.quarter == f.quarter.min()]
    g, g1 = f.groupby(column, observed=True), q1.groupby(column, observed=True)
    t = pd.DataFrame({
        "loans": g1.size(), "start_balance_$m": g1.balance.sum() / 1e6,
        "el_net_$m": g.el_net.sum() / 1e6, "el_gross_$m": g.el_gross.sum() / 1e6,
        "pd_12q": g.default_in_q.sum() / g1.size(),
        "lgd_net": g.el_net.sum() / g.defaulted_ead.sum(),
    })
    t["loss_rate_net"] = t["el_net_$m"] / t["start_balance_$m"]
    t["balance_share"] = t["start_balance_$m"] / t["start_balance_$m"].sum()
    t["el_share"] = t["el_net_$m"] / t["el_net_$m"].sum()
    t["concentration"] = t.el_share / t.balance_share
    return t


def by_sa2(r: ELResult, book: pd.DataFrame, areas: pd.DataFrame, min_loans: int = 30) -> pd.DataFrame:
    """Loss rate per SA2 (map-ready), with its SA4. SA2s with few loans are flagged, not dropped."""
    t = by_segment(r, "sa2_code", book, areas).reset_index()
    t = t.merge(areas[["sa2_code", "sa2_name", "sa4_code", "maturity", "price_rel", "hpi_beta",
                       "unemployment_rate_now"]], on="sa2_code", how="left")
    t["enough_loans"] = t.loans >= min_loans
    t.insert(0, "scenario_id", r.scenario_id)
    return t.sort_values("loss_rate_net", ascending=False).reset_index(drop=True)


def concentration_curve(sa2: pd.DataFrame, shares=(0.1, 0.2, 0.5)) -> pd.Series:
    """Share of the loss that sits in the worst x% of SA2s, next to their share of the balance."""
    t = sa2.sort_values("loss_rate_net", ascending=False)
    out = {}
    for s in shares:
        top = t.head(max(1, round(len(t) * s)))
        out[f"worst {s:.0%} of SA2s: share of EL"] = top.el_share.sum()
        out[f"worst {s:.0%} of SA2s: share of balance"] = top.balance_share.sum()
    return pd.Series(out)


def attribution(base: ELResult, stressed: ELResult, protection: str | None = None) -> pd.DataFrame:
    """Split the change in EL from `base` to `stressed` into PD, EAD and LGD effects.

    EL is a product, so 'how much is due to PD?' depends on the order you swap
    factors in. Shapley averages over every order: the three effects always add
    up exactly to the total change, and no factor is favoured by going first.
    Done loan-quarter by loan-quarter, so mix effects stay with the right factor.
    """
    protection = protection or stressed.protection
    keys = ["loan_id", "quarter"]
    cols = {"PD": "default_in_q", "EAD": "ead", "LGD": f"lgd_{protection}"}
    a = base.loan_quarter[keys + list(cols.values())]
    b = stressed.loan_quarter[keys + list(cols.values())]
    m = a.merge(b, on=keys, suffixes=("_b", "_s"))
    names = list(cols)
    n = len(names)

    def el_of(switched):
        v = np.ones(len(m))
        for k, c in cols.items():
            v = v * m[f"{c}_s" if k in switched else f"{c}_b"].to_numpy()
        return v.sum()

    eff = {}
    for k in names:
        others = [o for o in names if o != k]
        tot = 0.0
        for size in range(n):
            for S in itertools.combinations(others, size):
                w = math.factorial(size) * math.factorial(n - size - 1) / math.factorial(n)
                tot += w * (el_of(set(S) | {k}) - el_of(set(S)))
        eff[k] = tot
    base_el, stress_el = el_of(set()), el_of(set(names))
    out = pd.DataFrame({"$m": {"BASE EL": base_el / 1e6, **{f"{k} effect": v / 1e6 for k, v in eff.items()},
                               f"{stressed.scenario_id} EL": stress_el / 1e6}})
    out["share of change"] = np.nan
    for k, v in eff.items():
        out.loc[f"{k} effect", "share of change"] = v / (stress_el - base_el) if stress_el != base_el else np.nan
    out.attrs["note"] = f"{base.scenario_id} -> {stressed.scenario_id}, EL {protection} of LMI/HGS"
    return out


def capital_sensitivity(setup: "Setup", loss: le.LossResult, pit_weights=(0.0, 0.25, 0.5, 1.0),
                        profit_rates=(0.0, 0.01)) -> pd.DataFrame:
    """CET1 trough for one scenario across the two settings the capital view is most sensitive to.

    Re-uses the scenario's loss result: only the capital arithmetic is redone, so
    it is quick enough for a dashboard slider.
    """
    rows = {}
    for pp in profit_rates:
        rows[f"profit {pp:.1%} a year"] = {
            f"pit_weight {w:g}": setup.attach(loss, replace(setup.capital_settings, pit_weight=w,
                                                            pre_provision_profit_rate_pa=pp)).capital.cet1_ratio.min()
            for w in pit_weights}
    return pd.DataFrame(rows).T


def irb_teaching_table(s: CapitalSettings | None = None,
                       pds=(0.003, 0.01, 0.03, 0.10), lgds=(0.10, 0.20, 0.30)) -> pd.DataFrame:
    """Risk weight for an owner-occupier P&I mortgage at a few PDs and LGDs: the shape of the formula."""
    s = s or CapitalSettings.from_config()
    rows = {}
    for lg in lgds:
        k = irb_k(np.array(pds), np.full(len(pds), lg), s.asset_correlation, s.confidence)
        rows[f"LGD {lg:.0%}"] = np.maximum(k * 12.5 * s.rw_multiplier["owner_occupier_pi"], s.rw_floor) * s.scaling_factor
    return pd.DataFrame(rows, index=[f"PD {p:.1%}" for p in pds]).T


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Expected loss and capital view for the preset scenarios (placeholder models).")
    ap.add_argument("--db", default=os.path.join(os.path.dirname(HERE), "output", "sa_mortgages.sqlite"))
    ap.add_argument("--scenario", action="append", help="preset id (repeatable); default all")
    ap.add_argument("--out", help="folder for el_headline.csv, el_by_quarter.csv, capital_by_quarter.csv, "
                                  "el_by_segment.csv, el_by_sa2.csv, el_attribution.csv")
    a = ap.parse_args(argv)
    book, areas = pdm.load_book(a.db)
    cfg = sc.load_config()
    pd_model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
    setup = Setup.build(book, areas, cfg.anchors, pd_model, le.SimpleEAD.from_config(), le.CollateralLGD.from_config())
    ids = a.scenario or list(cfg.presets)
    if "BASE" not in ids:
        ids = ["BASE"] + ids
    res = {i: setup.run(cfg.presets[i]) for i in ids}
    sev = "SEVERE" if "SEVERE" in res else ids[-1]
    s = setup.capital_settings

    print("PLACEHOLDER PD, EAD and LGD models: the numbers show the method, not a real bank's losses.")
    print(f"Starting book ${res['BASE'].starting_balance / 1e9:.2f}bn performing; starting RWA "
          f"${setup.starting_rwa / 1e9:.2f}bn (average risk weight {setup.starting_rwa / res['BASE'].starting_balance:.1%}); "
          f"CET1 {s.starting_cet1_ratio:.1%} = ${s.starting_cet1_ratio * setup.starting_rwa / 1e6:,.0f}m\n")
    head = headline(res)
    attrs = {i: attribution(res["BASE"], r) for i, r in res.items() if i != "BASE"}
    segs = {c: by_segment(res[sev], c, book, areas) for c in
            ["first_home_buyer", "lvr_band_today", "suburb_maturity", "loan_purpose", "repayment_type",
             "lmi_insured", "region_name"]}
    sa2 = by_sa2(res[sev], book, areas)
    pct = "{:.2%}".format
    with pd.option_context("display.width", 220, "display.max_columns", None, "display.float_format", "{:.4f}".format):
        print("12 quarters, per scenario\n", head, "\n")
        print("Cumulative net loss rate by quarter\n",
              pd.concat([r.by_quarter for r in res.values()]).pivot(index="quarter", columns="scenario_id",
                                                                    values="cum_loss_rate_net")[ids], "\n")
        print("CET1 ratio by quarter\n",
              pd.concat([r.capital for r in res.values()]).pivot(index="quarter", columns="scenario_id",
                                                                 values="cet1_ratio")[ids], "\n")
        print(f"Why EL rises from BASE to {sev} (Shapley split, $m)\n", attrs.get(sev), "\n")
        for c in ["first_home_buyer", "lvr_band_today", "suburb_maturity", "loan_purpose"]:
            print(f"{sev}: EL by {c}\n",
                  segs[c][["loans", "balance_share", "el_share", "concentration", "loss_rate_net", "pd_12q", "lgd_net"]],
                  "\n")
        print(f"{sev}: where the loss sits across SA2s\n", concentration_curve(sa2).map(pct), "\n")
        print(f"{sev}: EL by SA4 (rollup of SA2s)\n",
              segs["region_name"][["balance_share", "el_share", "concentration", "loss_rate_net"]], "\n")
        print(f"{sev}: CET1 trough by how far risk weights follow the scenario (pit_weight) and by profit\n",
              capital_sensitivity(setup, res[sev].loss).map(pct), "\n")
        print(f"Capital buffers: restrictions below {s.buffer_floor_ratio:.2%}, minimum {s.minimum_ratio:.1%}\n")
        print("Risk weight of an owner-occupier P&I loan (APS 113 formula, x1.4, x1.1)\n",
              irb_teaching_table(s).map(pct))
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        head.to_csv(os.path.join(a.out, "el_headline.csv"))
        pd.concat([r.by_quarter for r in res.values()]).to_csv(os.path.join(a.out, "el_by_quarter.csv"), index=False)
        pd.concat([r.capital for r in res.values()]).to_csv(os.path.join(a.out, "capital_by_quarter.csv"), index=False)
        pd.concat([t.reset_index().rename(columns={c: "segment"}).assign(segment_type=c, scenario_id=sev)
                   for c, t in segs.items()]).to_csv(os.path.join(a.out, "el_by_segment.csv"), index=False)
        pd.concat([by_sa2(r, book, areas) for r in res.values()]).to_csv(os.path.join(a.out, "el_by_sa2.csv"),
                                                                        index=False)
        pd.concat([t.assign(scenario_id=i) for i, t in attrs.items()]).to_csv(os.path.join(a.out, "el_attribution.csv"))
        print("\nwrote", a.out)


if __name__ == "__main__":
    main()
