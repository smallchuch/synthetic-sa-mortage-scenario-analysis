"""Exposure at default (EAD) and loss given default (LGD) along a scenario path.

Stage 3 of the stress engine. THESE ARE PLACEHOLDER MODELS: every setting is a
judgement call with a "why" note in lgd_ead_config.json, not an estimate from
real loss data. Like the PD model, each can be swapped for a real one.

Stage 2 answered "who stops paying, and when?". This stage answers "if they do,
how much is owed, and how much of it do we lose?". Both are worked out for every
loan in every quarter, as if the loan defaulted in that quarter. Stage 4 weights
them by the chance it actually defaults then: EL = PD x LGD x EAD.

EAD (how much is owed at default)
    scheduled balance at the start of the default quarter      (Stage 2 amortises it)
  + about three months of missed interest, capitalised         (default = 90+ days)
  + the share of undrawn redraw drawn down before default      (credit conversion factor)
    Offset balances are not netted: a struggling borrower spends them first.

LGD (what share of EAD is lost), two outcomes:
  * cure (catch up, refinance, sell voluntarily): small loss, `cure_loss_rate`
  * forced sale, with probability P(sale) rising with LVR at default:
        value at sale   = today's value x (1 + SA2 house-price change in the sale quarter)
        sale price      = value at sale x (1 - forced-sale discount)
        net proceeds    = sale price x (1 - sale costs) - holding costs over the workout
        recovery (PV)   = net proceeds discounted back to default at the loan rate
        shortfall       = max(EAD - recovery, 0)
  LGD_gross = P(sale) x shortfall / EAD + (1 - P(sale)) x cure_loss_rate
  LGD_net   = the same after LMI claims and Home Guarantee Scheme payments.

Swapping a model: an EAD model is anything with a `name` and `predict(frame) ->
array of EAD dollars`; an LGD model is anything with a `name` and
`predict(frame) -> DataFrame` with at least `lgd_gross` and `lgd_net`. The frame
is `loss_drivers`: the Stage 2 loan-quarter table plus the property value path
and the static loan facts LGD needs.

Quick use:
    >>> from stress_engine import scenarios as sc, pd_model as pdm, lgd_ead as le
    >>> book, areas = pdm.load_book("output/sa_mortgages.sqlite")
    >>> cfg = sc.load_config()
    >>> pd_model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
    >>> ead, lgd = le.SimpleEAD.from_config(), le.CollateralLGD.from_config()
    >>> res = le.run(book, areas, cfg.presets["SEVERE"], cfg.anchors, pd_model, ead, lgd)
    >>> res.by_quarter            # EAD, LGD and P(sale) per quarter
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Mapping, Protocol, runtime_checkable

import numpy as np
import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from stress_engine import pd_model as pdm  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LGD_EAD_CONFIG = os.path.join(HERE, "lgd_ead_config.json")

STATIC_COLUMNS = ["loan_id", "sa2_code", "dwelling_type", "redraw_available", "offset_balance",
                  "current_balance", "current_indexed_valuation", "lmi_insured", "home_guarantee_scheme",
                  "lvr_at_origination", "valuation_at_origination"]


def load_config(path: str = DEFAULT_LGD_EAD_CONFIG) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _clean(d: Mapping) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


# ----------------------------------------------------------------------------
# Model-free: the facts EAD and LGD need, per loan per quarter
# ----------------------------------------------------------------------------
def loss_drivers(loan_quarter: pd.DataFrame, book: pd.DataFrame, sa2_paths: pd.DataFrame) -> pd.DataFrame:
    """Stage 2's loan-quarter table plus static loan facts and the property value path.

    `property_value` is today's indexed value moved by the loan's SA2 house-price
    path in that quarter. Any LGD model can read the value in a later quarter from
    the same loan's later rows (that is how the sale quarter is found).
    """
    d = loan_quarter.merge(book[STATIC_COLUMNS], on="loan_id", how="left")
    hpi = sa2_paths[["sa2_code", "quarter", "sa2_hpi_change_from_now"]]
    d = d.merge(hpi, on=["sa2_code", "quarter"], how="left")
    d["property_value"] = d.current_indexed_valuation * (1 + d.sa2_hpi_change_from_now)
    return d.sort_values(["loan_id", "quarter"]).reset_index(drop=True)


# ----------------------------------------------------------------------------
# EAD
# ----------------------------------------------------------------------------
@runtime_checkable
class EADModel(Protocol):
    name: str

    def predict(self, frame: pd.DataFrame) -> np.ndarray: ...


@dataclass
class SimpleEAD:
    """Placeholder EAD: scheduled balance + capitalised arrears + CCF x undrawn redraw."""
    months_of_arrears_capitalised: float = 3
    redraw_ccf: float = 0.75
    offset_netting: bool = False
    name: str = "simple_ead_placeholder"

    def components(self, f: pd.DataFrame) -> pd.DataFrame:
        bal = f.balance.to_numpy(dtype=float)
        arrears = bal * f.rate.to_numpy() / 1200 * self.months_of_arrears_capitalised
        redraw = self.redraw_ccf * f.redraw_available.to_numpy(dtype=float)
        offset = -np.minimum(f.offset_balance.to_numpy(dtype=float), bal) if self.offset_netting else np.zeros(len(f))
        return pd.DataFrame({"scheduled_balance": bal, "capitalised_arrears": arrears,
                             "redraw_drawn": redraw, "offset_netted": offset}, index=f.index)

    def predict(self, f: pd.DataFrame) -> np.ndarray:
        return np.maximum(self.components(f).sum(axis=1).to_numpy(), 0)

    @classmethod
    def from_config(cls, path: str = DEFAULT_LGD_EAD_CONFIG, **overrides) -> "SimpleEAD":
        return cls(**{**_clean(load_config(path)["ead"]), **overrides})


# ----------------------------------------------------------------------------
# LGD
# ----------------------------------------------------------------------------
@runtime_checkable
class LGDModel(Protocol):
    name: str

    def predict(self, frame: pd.DataFrame) -> pd.DataFrame: ...


@dataclass
class CollateralLGD:
    """Placeholder LGD: cure-or-sale, with the sale valued on the scenario's house-price path."""
    workout_quarters: int = 4
    forced_sale_discount: Mapping = field(default_factory=lambda: {"House": 0.10, "Townhouse": 0.12,
                                                                   "Unit/Apartment": 0.15})
    sale_costs_share_of_price: float = 0.03
    holding_costs_share_of_value_per_year: float = 0.02
    discount_rate_premium: float = 0.0
    possession: Mapping = field(default_factory=lambda: {"intercept": -0.85, "lvr_slope": 6.0, "lvr_pivot": 0.80})
    cure_loss_rate: float = 0.01
    lmi_claim_paid_share: float = 0.85
    home_guarantee_max_share_of_value: float = 0.15
    lgd_floor: float = 0.0
    name: str = "collateral_lgd_placeholder"

    def p_sale(self, lvr_at_default) -> np.ndarray:
        p = self.possession
        z = p["intercept"] + p["lvr_slope"] * (np.asarray(lvr_at_default, dtype=float) - p["lvr_pivot"])
        return 1 / (1 + np.exp(-z))

    def waterfall(self, f: pd.DataFrame) -> pd.DataFrame:
        """Every step from EAD to LGD, one column each, so any LGD can be explained.

        Needs `ead` (from the EAD model) and the loss_drivers columns. Rows must be
        sorted by loan and quarter, with every quarter present for each loan.
        """
        W = int(self.workout_quarters)
        ead = np.maximum(f.ead.to_numpy(dtype=float), 1.0)
        value_default = f.property_value.to_numpy(dtype=float)
        # value in the sale quarter: the same loan's row W quarters later, else its last row
        g = f.groupby("loan_id").property_value
        value_sale = g.shift(-W).fillna(g.transform("last")).to_numpy(dtype=float) if W > 0 else value_default
        years = W / 4
        disc = f.dwelling_type.map(self.forced_sale_discount).fillna(max(self.forced_sale_discount.values()))
        sale_price = value_sale * (1 - disc.to_numpy())
        net = sale_price * (1 - self.sale_costs_share_of_price) \
            - value_sale * self.holding_costs_share_of_value_per_year * years
        r = f.rate.to_numpy() / 100 + self.discount_rate_premium
        pv = np.maximum(net, 0) / (1 + r) ** years
        shortfall = np.maximum(ead - pv, 0)
        lvr_default = ead / np.maximum(value_default, 1)
        p_sale = self.p_sale(lvr_default)
        # credit protection, paid on the sale shortfall
        lmi = (f.lmi_insured.to_numpy() == 1) * self.lmi_claim_paid_share * shortfall
        guaranteed = np.clip(f.lvr_at_origination.to_numpy() - 0.80, 0, self.home_guarantee_max_share_of_value) \
            * f.valuation_at_origination.to_numpy()
        hgs = (f.home_guarantee_scheme.to_numpy() == 1) * np.minimum(shortfall, guaranteed)
        lgd_sale_gross = shortfall / ead
        lgd_sale_net = (shortfall - lmi - hgs) / ead
        lgd_gross = p_sale * lgd_sale_gross + (1 - p_sale) * self.cure_loss_rate
        lgd_net = p_sale * lgd_sale_net + (1 - p_sale) * self.cure_loss_rate
        return pd.DataFrame({
            "lvr_at_default": lvr_default, "value_at_default": value_default, "value_at_sale": value_sale,
            "forced_sale_discount": disc.to_numpy(), "sale_price": sale_price, "net_sale_proceeds": net,
            "recovery_pv": pv, "shortfall": shortfall, "p_sale": p_sale,
            "lmi_recovery": lmi, "guarantee_recovery": hgs,
            "lgd_sale_gross": lgd_sale_gross, "lgd_sale_net": lgd_sale_net,
            "lgd_gross": np.maximum(lgd_gross, self.lgd_floor), "lgd_net": np.maximum(lgd_net, self.lgd_floor),
        }, index=f.index)

    def predict(self, f: pd.DataFrame) -> pd.DataFrame:
        return self.waterfall(f)

    @classmethod
    def from_config(cls, path: str = DEFAULT_LGD_EAD_CONFIG, **overrides) -> "CollateralLGD":
        return cls(**{**_clean(load_config(path)["lgd"]), **overrides})


# ----------------------------------------------------------------------------
# Run and summarise
# ----------------------------------------------------------------------------
@dataclass
class LossResult:
    scenario_id: str
    pd_model: str
    ead_model: str
    lgd_model: str
    loan_quarter: pd.DataFrame     # Stage 2 columns + ead + LGD waterfall
    by_quarter: pd.DataFrame       # portfolio view per quarter
    pd_result: pdm.PDResult


def attach(pd_res: pdm.PDResult, book: pd.DataFrame, sa2_paths: pd.DataFrame,
           ead_model: EADModel, lgd_model: LGDModel) -> LossResult:
    """Add EAD and LGD to a Stage 2 result (same scenario's SA2 paths)."""
    if not isinstance(ead_model, EADModel) or not isinstance(lgd_model, LGDModel):
        raise TypeError("models need a `name` and a `predict(frame)` method")
    f = loss_drivers(pd_res.loan_quarter, book, sa2_paths)
    f["ead"] = ead_model.predict(f)
    out = lgd_model.predict(f)
    missing = {"lgd_gross", "lgd_net"} - set(out.columns)
    if missing:
        raise ValueError(f"LGD model output lacks {sorted(missing)}")
    f = pd.concat([f, out.drop(columns=[c for c in out.columns if c in f.columns])], axis=1)
    return LossResult(pd_res.scenario_id, pd_res.model_name, ead_model.name, lgd_model.name,
                      f, summarise(f, pd_res.scenario_id), pd_res)


def summarise(f: pd.DataFrame, scenario_id: str) -> pd.DataFrame:
    """Per quarter: EAD and LGD for the whole book, and for the loans expected to default.

    'If all defaulted' columns weight every loan by its EAD: what LGD looks like
    across the book in that quarter. 'Defaulters' columns weight by expected
    defaulted EAD (default_in_q x EAD): the LGD that will actually apply, since
    the loans most likely to default are also the high-LVR ones.
    """
    def wavg(x, w):
        return float(np.average(x, weights=w)) if w.sum() > 0 else np.nan

    rows = []
    for q, x in f.groupby("quarter"):
        w_def = (x.default_in_q * x.ead).to_numpy()
        row = {
            "quarter": q, "ead_total": x.ead.sum(), "ead_to_balance": x.ead.sum() / x.balance.sum(),
            "lgd_gross_if_all_defaulted": wavg(x.lgd_gross, x.ead), "lgd_net_if_all_defaulted": wavg(x.lgd_net, x.ead),
            "lgd_gross_defaulters": wavg(x.lgd_gross, w_def), "lgd_net_defaulters": wavg(x.lgd_net, w_def),
            "expected_defaulted_ead": w_def.sum(),
        }
        # waterfall columns, present for CollateralLGD (a swapped-in model may not give them)
        if "p_sale" in x:
            row["p_sale_defaulters"] = wavg(x.p_sale, w_def)
        if "lvr_at_default" in x:
            row["mean_lvr_at_default"] = x.lvr_at_default.mean()
        if "shortfall" in x:
            row["share_with_shortfall"] = float((x.shortfall > 0).mean())
        rows.append(row)
    out = pd.DataFrame(rows)
    out.insert(0, "scenario_id", scenario_id)
    return out


def run_paths(book, areas, state_paths, sa2_paths, anchors, pd_model, ead_model, lgd_model,
              projection: Mapping | None = None) -> LossResult:
    """PD, EAD and LGD for one scenario given its built paths (dashboard entry point)."""
    pd_res = pdm.run_paths(book, areas, state_paths, sa2_paths, anchors, pd_model, projection)
    return attach(pd_res, book, sa2_paths, ead_model, lgd_model)


def run(book, areas, scenario: sc.Scenario, anchors: sc.Anchors, pd_model, ead_model, lgd_model,
        projection: Mapping | None = None) -> LossResult:
    sp = sc.build_paths(scenario, anchors)
    return run_paths(book, areas, sp, sc.to_sa2(sp, areas, anchors), anchors, pd_model, ead_model, lgd_model,
                     projection)


def lgd_by_band(res: LossResult, quarter: int = 4, column: str = "lvr_at_default",
                bands=(0, .6, .7, .8, .9, 1.0, 1.1, 9)) -> pd.DataFrame:
    """LGD by LVR-at-default band in one quarter: the shape of the LGD curve."""
    x = res.loan_quarter[res.loan_quarter.quarter == quarter]
    b = pd.cut(x[column], list(bands), right=False)
    t = x.groupby(b, observed=True).agg(loans=("loan_id", "size"), p_sale=("p_sale", "mean"),
                                        lgd_sale_gross=("lgd_sale_gross", "mean"),
                                        lgd_gross=("lgd_gross", "mean"), lgd_net=("lgd_net", "mean"))
    return t


# ----------------------------------------------------------------------------
# Teaching example: one borrower's loss waterfall
# ----------------------------------------------------------------------------
TYPICAL_LOAN = {
    "loan_id": "EXAMPLE", "quarter": 1, "balance": 540_000.0, "rate": 6.2, "redraw_available": 10_000.0,
    "offset_balance": 0.0, "dwelling_type": "House", "lmi_insured": 0, "home_guarantee_scheme": 0,
    "lvr_at_origination": 0.80, "valuation_at_origination": 650_000.0,
}


def teaching_waterfall(ead_model: SimpleEAD, lgd_model: CollateralLGD, value_now: float = 720_000.0,
                       price_paths: Mapping[str, float] | None = None) -> pd.DataFrame:
    """One $540k loan on a $720k house (LVR 75%) defaulting now, sold a year later.

    Columns are house-price outcomes at the sale date; rows are the waterfall
    steps. Shows why LGD is near zero until prices fall far enough to eat the
    equity, then climbs quickly: the 'hockey stick'.
    """
    price_paths = price_paths or {"prices flat": 0.0, "prices -15%": -0.15, "prices -30%": -0.30,
                                  "prices -30%, LMI": -0.30}
    W = int(lgd_model.workout_quarters)
    cols = {}
    for label, chg in price_paths.items():
        rows = [{**TYPICAL_LOAN, "quarter": k + 1, "property_value": value_now * (1 + chg * min(k, W) / W)}
                for k in range(W + 1)]
        f = pd.DataFrame(rows)
        if "LMI" in label:
            f["lmi_insured"] = 1
        f["ead"] = ead_model.predict(f)
        w = lgd_model.waterfall(f).iloc[0]
        cols[label] = {
            "EAD": f.ead.iloc[0], "value at default": w.value_at_default, "value at sale": w.value_at_sale,
            "sale price after forced-sale discount": w.sale_price, "net proceeds after costs": w.net_sale_proceeds,
            "recovery (discounted to default)": w.recovery_pv, "shortfall if sold": w.shortfall,
            "LMI recovery": w.lmi_recovery, "LGD if sold (gross)": w.lgd_sale_gross,
            "P(forced sale)": w.p_sale, "LGD gross (cure or sale)": w.lgd_gross, "LGD net": w.lgd_net,
        }
    return pd.DataFrame(cols)


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="EAD and LGD per loan-quarter for the preset scenarios (placeholders).")
    ap.add_argument("--db", default=os.path.join(os.path.dirname(HERE), "output", "sa_mortgages.sqlite"))
    ap.add_argument("--scenario", action="append", help="preset id (repeatable); default all")
    ap.add_argument("--out", help="folder for lgd_ead_by_quarter.csv and lgd_ead_by_loan.csv")
    a = ap.parse_args(argv)
    book, areas = pdm.load_book(a.db)
    cfg = sc.load_config()
    pd_model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
    ead, lgd = SimpleEAD.from_config(), CollateralLGD.from_config()
    ids = a.scenario or list(cfg.presets)
    res = {i: run(book, areas, cfg.presets[i], cfg.anchors, pd_model, ead, lgd) for i in ids}
    byq = pd.concat([r.by_quarter for r in res.values()], ignore_index=True)

    def over_12q(r):
        x = r.loan_quarter
        w = x.default_in_q * x.ead
        return pd.Series({
            "ead_to_balance_q1": r.by_quarter.ead_to_balance.iloc[0],
            "expected_defaulted_ead_$m": w.sum() / 1e6,
            "p_sale": np.average(x.p_sale, weights=w), "lgd_gross": np.average(x.lgd_gross, weights=w),
            "lgd_net": np.average(x.lgd_net, weights=w),
            "lgd_gross_if_all_defaulted_q12": r.by_quarter.lgd_gross_if_all_defaulted.iloc[-1]})

    summary = pd.DataFrame({i: over_12q(r) for i, r in res.items()}).T
    piv = byq.pivot(index="quarter", columns="scenario_id", values="lgd_gross_defaulters")[ids]
    print(f"PLACEHOLDER models: EAD '{ead.name}', LGD '{lgd.name}', PD '{pd_model.name}'\n")
    with pd.option_context("display.width", 200, "display.max_columns", None, "display.float_format", "{:.4f}".format):
        print("Over 12 quarters, weighted by expected defaulted EAD\n", summary, "\n")
        print("LGD (gross) of the loans expected to default, by quarter\n", piv, "\n")
        sid = "SEVERE" if "SEVERE" in res else ids[-1]
        print(f"LGD by LVR at default, quarter 4, {sid}\n", lgd_by_band(res[sid]), "\n")
    with pd.option_context("display.width", 200, "display.max_columns", None, "display.float_format", "{:,.3f}".format):
        print("One loan's loss waterfall (LVR 75% today, sold a year after default)\n", teaching_waterfall(ead, lgd))
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        byq.to_csv(os.path.join(a.out, "lgd_ead_by_quarter.csv"), index=False)
        keep = ["loan_id", "quarter", "balance", "ead", "lvr_at_default", "p_sale", "lgd_gross", "lgd_net",
                "default_in_q"]
        pd.concat([r.loan_quarter[keep].assign(scenario_id=i) for i, r in res.items()]) \
            .to_csv(os.path.join(a.out, "lgd_ead_by_loan_quarter.csv"), index=False)
        print("\nwrote", a.out)


if __name__ == "__main__":
    main()
