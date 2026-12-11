"""Probability of default (PD): quarterly PD per loan along a scenario path.

Stage 2 of the stress engine. THIS IS A PLACEHOLDER MODEL. Its coefficients are
judgement calls (see pd_config.json), not estimates from real default data. It
exists to show what a PD model does inside a stress test and to give the later
stages (LGD, EAD, expected loss) something to run on. A properly estimated
model can replace it without changing anything else (see "Swapping the model").

The pipeline has two halves, kept apart on purpose:

1. `project_drivers`: what happens to each loan in each quarter of the scenario.
   The cash rate moves the loan's rate (variable now, fixed at expiry), the
   repayment is recalculated (interest-only loans switch to P&I at expiry), the
   balance amortises, the SA2 house-price path revalues the property, and the
   SA2 unemployment path changes the borrower's job-loss risk. Output: one row
   per loan per quarter with the risk drivers (DSR, LVR, payment shock, ...).
   This half is model-free: any PD model can consume it.

2. A PD model turns the drivers into a quarterly PD. The placeholder is a
   logistic ("logit") model:
       z = intercept + sum(coefficient x driver)        log-odds
       PD = 1 / (1 + exp(-z))                           probability this quarter
   Adding to the log-odds multiplies the odds, so risks that arrive together
   compound: thin equity x rate shock x job loss is far worse than the sum.

Then `run` chains the quarters: PD in each quarter is conditional on not having
defaulted before, so survival S_q = prod(1 - PD_k) and cumulative PD = 1 - S_q.

Swapping the model: anything with a `name` and a `predict(drivers) -> array of
quarterly PDs` works (the `PDModel` protocol). `FunctionPD` wraps a plain
function, including one that returns 12-month PDs.

Quick use:
    >>> from stress_engine import scenarios as sc, pd_model as pdm
    >>> book, areas = pdm.load_book("output/sa_mortgages.sqlite")
    >>> cfg = sc.load_config()
    >>> model = pdm.LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
    >>> res = pdm.run(book, areas, cfg.presets["SEVERE"], cfg.anchors, model)
    >>> res.by_quarter            # portfolio PD per quarter
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from dataclasses import dataclass, field
from typing import Callable, Mapping, Protocol, runtime_checkable

import numpy as np
import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from stress_engine import scenarios as sc  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PD_CONFIG = os.path.join(HERE, "pd_config.json")

BOOK_COLUMNS = [
    "loan_id", "loan_purpose", "current_balance", "offset_balance", "redraw_available", "interest_rate",
    "rate_type", "fixed_expiry_date", "revert_variable_rate", "repayment_type", "io_expiry_date",
    "remaining_term_months", "scheduled_monthly_repayment", "current_lvr", "dsr_gross", "seasoning_months",
    "arrears_bucket", "hardship_flag", "gross_income_current", "liquid_savings", "credit_score",
    "employment_type", "unemployment_sensitivity", "first_home_buyer", "current_indexed_valuation",
    "sa2_code", "sa2_name", "region_code", "region_name",
    # used by Stage 3 (LGD and EAD)
    "dwelling_type", "lmi_insured", "home_guarantee_scheme", "lvr_at_origination", "valuation_at_origination",
]

# Driver columns every PD model can rely on (one row per loan per quarter).
DRIVER_COLUMNS = [
    "loan_id", "quarter", "rate", "repayment", "balance", "dsr", "payment_shock", "lvr",
    "unemployment_change", "unemployment_change_x_sensitivity", "buffer_months", "credit_score",
    "employment_type", "arrears_bucket", "hardship_flag", "recent_fhb", "first_home_buyer",
]


# ----------------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------------
def load_book(db_path: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Loan book (one row per loan) and the SA2 driver table from the SQLite file."""
    with sqlite3.connect(db_path) as con:
        book = pd.read_sql(f"SELECT {', '.join(BOOK_COLUMNS)} FROM v_loan_book", con)
        areas = pd.read_sql("SELECT * FROM sa2_areas", con)
    return book, areas


def _month_index(dates: pd.Series) -> np.ndarray:
    """'YYYY-MM-DD' -> year*12 + month-1 (NaN where missing)."""
    d = pd.to_datetime(dates, errors="coerce")
    return (d.dt.year * 12 + d.dt.month - 1).to_numpy(dtype=float)


def _annuity(balance, rate_pct, months):
    i = rate_pct / 1200.0
    months = np.maximum(months, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        pmt = balance * i / (1 - (1 + i) ** -months)
    return np.where(i > 0, pmt, balance / months)


# ----------------------------------------------------------------------------
# Half 1: project each loan's risk drivers along the scenario (model-free)
# ----------------------------------------------------------------------------
def project_drivers(book: pd.DataFrame, state_paths: pd.DataFrame, sa2_paths: pd.DataFrame,
                    anchors: sc.Anchors, areas: pd.DataFrame, projection: Mapping | None = None) -> pd.DataFrame:
    """One row per performing loan per quarter, with the drivers a PD model needs.

    Loans already 90+ days past due are defaulted stock and are left out.
    `state_paths` and `sa2_paths` are one scenario from scenarios.build_paths / to_sa2.
    """
    proj = {"rate_pass_through": 1.0, "rate_floor": 0.5, "min_remaining_term_months": 12}
    proj.update({k: v for k, v in (projection or {}).items() if not k.startswith("_")})

    b = book[book.arrears_bucket < 90].reset_index(drop=True)
    n = len(b)
    H = len(state_paths)
    sp = state_paths.sort_values("quarter")
    dcash = (sp.cash_rate.to_numpy() - anchors.start["cash_rate"]) * proj["rate_pass_through"]

    # SA2 paths as (loan, quarter) matrices
    u_now = b[["sa2_code"]].merge(areas[["sa2_code", "unemployment_rate_now"]], on="sa2_code", how="left") \
        .unemployment_rate_now.to_numpy()
    piv_h = sa2_paths.pivot(index="sa2_code", columns="quarter", values="sa2_hpi_change_from_now")
    piv_u = sa2_paths.pivot(index="sa2_code", columns="quarter", values="sa2_unemployment_rate")
    hpi = piv_h.reindex(b.sa2_code).to_numpy()
    unemp = piv_u.reindex(b.sa2_code).to_numpy()

    # calendar: quarter q starts at month index start0 + 3(q-1)
    y, qq = int(anchors.first_period[:4]), int(anchors.first_period[-1])
    start0 = y * 12 + (qq - 1) * 3
    fixed_exp = _month_index(b.fixed_expiry_date)
    io_exp = _month_index(b.io_expiry_date)
    is_fixed = (b.rate_type == "Fixed").to_numpy()
    is_io = (b.repayment_type == "Interest-only").to_numpy()

    bal = b.current_balance.to_numpy(dtype=float).copy()
    pmt0 = b.scheduled_monthly_repayment.to_numpy(dtype=float)
    income = b.gross_income_current.to_numpy(dtype=float)
    value0 = b.current_indexed_valuation.to_numpy(dtype=float)
    liquid = (b.offset_balance + b.redraw_available + b.liquid_savings).to_numpy(dtype=float)
    rem0 = b.remaining_term_months.to_numpy(dtype=float)
    sens = b.unemployment_sensitivity.to_numpy(dtype=float)
    recent_fhb = ((b.first_home_buyer == 1) & (b.seasoning_months <= 36)).to_numpy()

    frames = []
    for k in range(H):
        q = k + 1
        mid = start0 + 3 * k + 1                      # middle month of the quarter
        fixed_now = is_fixed & ~(fixed_exp <= mid)
        io_now = is_io & ~(io_exp <= mid)
        floating = np.where(is_fixed, b.revert_variable_rate, b.interest_rate) + dcash[k]
        rate = np.maximum(np.where(fixed_now, b.interest_rate, floating), proj["rate_floor"])
        rem = np.maximum(rem0 - 3 * k, proj["min_remaining_term_months"])
        pmt = np.where(io_now, bal * rate / 1200, _annuity(bal, rate, rem))
        value = value0 * (1 + hpi[:, k])
        lvr = bal / np.maximum(value, 1)
        du = unemp[:, k] - u_now
        frames.append(pd.DataFrame({
            "loan_id": b.loan_id.to_numpy(), "quarter": q, "rate": rate, "repayment": pmt, "balance": bal,
            "dsr": pmt * 12 / np.maximum(income, 1), "payment_shock": pmt / np.maximum(pmt0, 1) - 1,
            "lvr": lvr, "unemployment_change": du, "unemployment_change_x_sensitivity": du * sens,
            "buffer_months": liquid / np.maximum(pmt, 1),
        }))
        # roll the balance forward three months (P&I amortises, IO does not)
        i = rate / 1200
        grow = (1 + i) ** 3
        with np.errstate(divide="ignore", invalid="ignore"):
            amort = np.where(i > 0, bal * grow - pmt * (grow - 1) / i, bal - 3 * pmt)
        bal = np.where(io_now, bal, np.maximum(amort, 0))

    d = pd.concat(frames, ignore_index=True)
    static = pd.DataFrame({
        "loan_id": b.loan_id, "credit_score": b.credit_score, "employment_type": b.employment_type,
        "arrears_bucket": b.arrears_bucket, "hardship_flag": b.hardship_flag, "recent_fhb": recent_fhb.astype(int),
        "first_home_buyer": b.first_home_buyer})
    d = d.merge(static, on="loan_id", how="left")
    return d[DRIVER_COLUMNS]


# ----------------------------------------------------------------------------
# Half 2: the PD model (swappable)
# ----------------------------------------------------------------------------
@runtime_checkable
class PDModel(Protocol):
    """Anything that maps the driver table to a quarterly PD per row."""
    name: str

    def predict(self, drivers: pd.DataFrame) -> np.ndarray: ...


def annual_to_quarterly(pd_12m) -> np.ndarray:
    """Constant-hazard conversion: 1 - (1 - PD_12m)^(1/4)."""
    return 1 - (1 - np.clip(np.asarray(pd_12m, dtype=float), 0, 1)) ** 0.25


@dataclass
class FunctionPD:
    """Wrap any function drivers -> PD as a model. Set horizon='annual' if it returns 12-month PDs.

    Example, plugging in an external scorecard:
        FunctionPD("my_model", lambda d: my_model.predict_proba(features(d))[:, 1], horizon="annual")
    """
    name: str
    fn: Callable[[pd.DataFrame], np.ndarray]
    horizon: str = "quarterly"

    def predict(self, drivers: pd.DataFrame) -> np.ndarray:
        p = np.asarray(self.fn(drivers), dtype=float)
        return annual_to_quarterly(p) if self.horizon == "annual" else np.clip(p, 0, 1)


@dataclass
class LogisticPD:
    """The placeholder: a transparent logistic model with coefficients from pd_config.json."""
    coefficients: Mapping
    intercept: float = -7.0
    name: str = "logistic_placeholder"
    notes: Mapping = field(default_factory=dict)

    # --- the score, term by term (so every PD can be explained) ---------------
    def contributions(self, d: pd.DataFrame) -> pd.DataFrame:
        c = self.coefficients
        q = d.quarter.to_numpy()
        lvr, dsr = d.lvr.to_numpy(), d.dsr.to_numpy()
        ushock = d.unemployment_change_x_sensitivity.to_numpy()
        neg_eq = lvr > c["negative_equity"]["threshold"]
        strain = (dsr > c["double_trigger"]["dsr_threshold"]) | (ushock > c["double_trigger"]["unemployment_threshold"])
        arr = c["arrears_at_start"]
        arr_coef = d.arrears_bucket.astype(str).map({k: v for k, v in arr["values"].items()}).fillna(0).to_numpy()
        emp = d.employment_type.map(c["employment"]["values"]).fillna(0).to_numpy()
        return pd.DataFrame({
            "intercept": np.full(len(d), self.intercept),
            "serviceability": c["dsr_excess"]["value"] * np.maximum(dsr - c["dsr_excess"]["threshold"], 0),
            "payment_shock": c["payment_shock"]["value"] * np.maximum(d.payment_shock.to_numpy(), 0),
            "unemployment": c["unemployment_change"]["value"] * ushock,
            "thin_equity": c["lvr_over_80"]["value"] * np.maximum(lvr - c["lvr_over_80"]["threshold"], 0),
            "negative_equity": c["negative_equity"]["value"] * np.maximum(lvr - c["negative_equity"]["threshold"], 0),
            "double_trigger": c["double_trigger"]["value"] * (neg_eq & strain),
            "buffer": c["buffer"]["value"] * np.log1p(np.maximum(d.buffer_months.to_numpy(), 0)),
            "credit_score": c["credit_score"]["value"] * (d.credit_score.to_numpy() - 780) / 100,
            "employment": emp,
            "arrears_at_start": arr_coef * arr["decay_per_quarter"] ** (q - 1),
            "hardship": c["hardship"]["value"] * d.hardship_flag.to_numpy()
            * c["hardship"]["decay_per_quarter"] ** (q - 1),
            "recent_fhb": c["recent_first_home_buyer"]["value"] * d.recent_fhb.to_numpy(),
        }, index=d.index)

    def score(self, d: pd.DataFrame) -> np.ndarray:
        return self.contributions(d).sum(axis=1).to_numpy()

    def predict(self, d: pd.DataFrame) -> np.ndarray:
        return 1 / (1 + np.exp(-self.score(d)))

    # --- calibration: set the level, keep the shape -------------------------
    def calibrate(self, today_drivers: pd.DataFrame, target_annual_pd: float) -> "LogisticPD":
        """Solve the intercept so the book's average 12-month PD today equals the target.

        `today_drivers` are quarter-1 drivers under a no-change scenario. Only the
        intercept moves, so the relative ranking and the stress sensitivities
        (the coefficients) are untouched. Bisection: PD rises with the intercept.
        """
        rest = self.score(today_drivers) - self.intercept
        lo, hi = -15.0, 5.0
        for _ in range(80):
            mid = (lo + hi) / 2
            p_q = 1 / (1 + np.exp(-(rest + mid)))
            if np.mean(1 - (1 - p_q) ** 4) < target_annual_pd:
                lo = mid
            else:
                hi = mid
        self.intercept = (lo + hi) / 2
        return self

    @classmethod
    def from_config(cls, path: str = DEFAULT_PD_CONFIG, book: pd.DataFrame | None = None,
                    areas: pd.DataFrame | None = None, anchors: sc.Anchors | None = None) -> "LogisticPD":
        """Build from pd_config.json. If a book is given, calibrate the intercept on it."""
        cfg = load_pd_config(path)
        m = cls(cfg["coefficients"], notes=cfg)
        if book is not None:
            today = today_drivers(book, areas, anchors, cfg.get("projection"))
            m.calibrate(today, cfg["calibration"]["target_annual_pd_today"])
        return m


def load_pd_config(path: str = DEFAULT_PD_CONFIG) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


NO_CHANGE = sc.Scenario("NO_CHANGE", "No change", "Every variable flat at today's level.", {})


def today_drivers(book, areas, anchors, projection=None) -> pd.DataFrame:
    """Quarter-1 drivers with the economy frozen at today: the calibration base."""
    sp = sc.build_paths(NO_CHANGE, anchors, horizon=1)
    d = project_drivers(book, sp, sc.to_sa2(sp, areas, anchors), anchors, areas, projection)
    return d


# ----------------------------------------------------------------------------
# Chaining the quarters and summarising
# ----------------------------------------------------------------------------
@dataclass
class PDResult:
    scenario_id: str
    model_name: str
    loan_quarter: pd.DataFrame     # drivers + pd_q, survival, default_in_q, cum_pd
    by_quarter: pd.DataFrame       # portfolio view per quarter
    defaulted_at_start: int


def run_paths(book, areas, state_paths, sa2_paths, anchors, model: PDModel,
              projection: Mapping | None = None) -> PDResult:
    """Quarterly PD per loan for one scenario given its built paths (dashboard entry point)."""
    if not isinstance(model, PDModel):
        raise TypeError("model needs a `name` and a `predict(drivers)` method")
    d = project_drivers(book, state_paths, sa2_paths, anchors, areas, projection)
    d["pd_q"] = np.clip(model.predict(d), 0, 1)
    d = d.sort_values(["loan_id", "quarter"]).reset_index(drop=True)
    # survival: still performing at the end of quarter q
    d["survival"] = (1 - d.pd_q).groupby(d.loan_id).cumprod()
    d["default_in_q"] = d.groupby("loan_id").survival.shift(1, fill_value=1.0) * d.pd_q  # unconditional
    d["cum_pd"] = 1 - d.survival
    d["exposure"] = d.balance
    g = d.groupby("quarter")
    by_q = pd.DataFrame({
        "pd_q_mean": g.pd_q.mean(),
        "pd_q_balance_weighted": g.apply(lambda x: np.average(x.pd_q, weights=x.exposure), include_groups=False),
        "annualised_pd": 1 - (1 - g.pd_q.mean()) ** 4,
        "expected_defaults": g.default_in_q.sum(),
        "cum_expected_defaults": g.default_in_q.sum().cumsum(),
        "cum_pd": g.cum_pd.mean(),
        "mean_dsr": g.dsr.mean(), "mean_lvr": g.lvr.mean(),
        "share_negative_equity": g.lvr.apply(lambda x: (x > 1).mean()),
    }).reset_index()
    sid = state_paths.scenario_id.iloc[0]
    by_q.insert(0, "scenario_id", sid)
    return PDResult(sid, model.name, d, by_q, int((book.arrears_bucket >= 90).sum()))


def run(book, areas, scenario: sc.Scenario, anchors: sc.Anchors, model: PDModel,
        projection: Mapping | None = None) -> PDResult:
    sp = sc.build_paths(scenario, anchors)
    return run_paths(book, areas, sp, sc.to_sa2(sp, areas, anchors), anchors, model, projection)


def loan_summary(res: PDResult, book: pd.DataFrame) -> pd.DataFrame:
    """One row per loan: 12-quarter cumulative PD, peak quarterly PD, peak DSR and LVR."""
    g = res.loan_quarter.groupby("loan_id")
    s = pd.DataFrame({"cum_pd_12q": g.cum_pd.last(), "peak_pd_q": g.pd_q.max(),
                      "peak_dsr": g.dsr.max(), "peak_lvr": g.lvr.max()}).reset_index()
    s.insert(0, "scenario_id", res.scenario_id)
    return s.merge(book, on="loan_id", how="left")


# ----------------------------------------------------------------------------
# Risk layering: show that risks multiply
# ----------------------------------------------------------------------------
def risk_layers(book: pd.DataFrame, areas: pd.DataFrame) -> pd.DataFrame:
    """Flags for four layered risks known today, and how many each loan carries."""
    u = book[["loan_id", "sa2_code"]].merge(areas[["sa2_code", "unemployment_rate_now"]], on="sa2_code")
    u_cut = areas.unemployment_rate_now.quantile(0.8)
    f = pd.DataFrame({
        "loan_id": book.loan_id,
        "high_lvr": book.current_lvr > 0.80,
        "recent_fhb": (book.first_home_buyer == 1) & (book.seasoning_months <= 36),
        "high_dsr": book.dsr_gross > 0.35,
        "weak_job_market": book.loan_id.map(u.set_index("loan_id").unemployment_rate_now) >= u_cut,
    })
    f["layers"] = f[["high_lvr", "recent_fhb", "high_dsr", "weak_job_market"]].sum(axis=1)
    return f


def layering_table(results: Mapping[str, PDResult], book: pd.DataFrame, areas: pd.DataFrame) -> pd.DataFrame:
    """12-quarter cumulative PD by number of risk layers, per scenario, and the stress multiple."""
    f = risk_layers(book, areas)
    out = []
    for sid, r in results.items():
        last = r.loan_quarter[r.loan_quarter.quarter == r.loan_quarter.quarter.max()][["loan_id", "cum_pd"]]
        x = last.merge(f, on="loan_id")
        t = x.groupby("layers").agg(loans=("loan_id", "size"), cum_pd=("cum_pd", "mean"))
        t["scenario_id"] = sid
        out.append(t.reset_index())
    t = pd.concat(out).pivot(index=["layers"], columns="scenario_id", values="cum_pd")
    t.insert(0, "loans", f.groupby("layers").size().reindex(t.index))
    return t


def what_if(model: LogisticPD, base_row: Mapping, shocks: Mapping[str, Mapping]) -> pd.DataFrame:
    """Teaching table: one borrower, shocks applied alone and together.

    base_row: driver values for one loan-quarter. shocks: name -> driver overrides.
    Returns quarterly PD, odds and the multiple of the base odds for each case
    and for all shocks combined.
    """
    cases = {"base": dict(base_row)}
    for k, ch in shocks.items():
        cases[k] = {**base_row, **ch}
    combo = dict(base_row)
    for ch in shocks.values():
        combo.update(ch)
    cases["all together"] = combo
    d = pd.DataFrame(cases.values(), index=list(cases))
    p = model.predict(d)
    odds = p / (1 - p)
    return pd.DataFrame({"pd_quarterly": p, "odds_multiple": odds / odds[0], "pd_multiple": p / p[0]}, index=d.index)


TYPICAL_BORROWER = {
    "quarter": 4, "dsr": 0.28, "payment_shock": 0.0, "lvr": 0.75, "unemployment_change_x_sensitivity": 0.0,
    "buffer_months": 12.0, "credit_score": 780, "employment_type": "PAYG full-time", "arrears_bucket": 0,
    "hardship_flag": 0, "recent_fhb": 0,
}
TEACHING_SHOCKS = {
    "rates +200bp": {"dsr": 0.34, "payment_shock": 0.20, "buffer_months": 10.0},
    "prices -30%": {"lvr": 1.07},
    "unemployment +3pts": {"unemployment_change_x_sensitivity": 3.3},
    "recent first home buyer, small buffer": {"recent_fhb": 1, "buffer_months": 3.0},
}


def teaching_example(model: LogisticPD) -> pd.DataFrame:
    """What-if table for one typical borrower: each shock alone, then all together."""
    return what_if(model, TYPICAL_BORROWER, TEACHING_SHOCKS)


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Quarterly PD per loan for the preset scenarios (placeholder model).")
    ap.add_argument("--db", default=os.path.join(os.path.dirname(HERE), "output", "sa_mortgages.sqlite"))
    ap.add_argument("--scenario", action="append", help="preset id (repeatable); default all")
    ap.add_argument("--out", help="folder for pd_by_quarter.csv, pd_by_loan.csv, pd_layering.csv")
    a = ap.parse_args(argv)
    book, areas = load_book(a.db)
    cfg = sc.load_config()
    model = LogisticPD.from_config(book=book, areas=areas, anchors=cfg.anchors)
    ids = a.scenario or list(cfg.presets)
    res = {i: run(book, areas, cfg.presets[i], cfg.anchors, model) for i in ids}
    byq = pd.concat([r.by_quarter for r in res.values()], ignore_index=True)
    piv = byq.pivot(index="quarter", columns="scenario_id", values="pd_q_mean")[ids]
    cum = byq[byq.quarter == byq.quarter.max()].set_index("scenario_id")[["cum_pd", "cum_expected_defaults"]].loc[ids]
    lay = layering_table(res, book, areas)
    print(f"PLACEHOLDER PD model '{model.name}', intercept {model.intercept:.3f} "
          f"(calibrated to {model.notes['calibration']['target_annual_pd_today']:.1%} 12-month PD today)")
    print(f"{next(iter(res.values())).defaulted_at_start} loans already 90+ days past due: defaulted stock, not projected\n")
    with pd.option_context("display.width", 160, "display.float_format", "{:.4f}".format):
        print("Quarterly PD (mean across performing loans)\n", piv, "\n")
        print("12-quarter cumulative PD and expected number of defaults\n", cum, "\n")
        print("12-quarter cumulative PD by number of risk layers\n", lay, "\n")
        print("One typical borrower, shocks alone and together (quarterly PD)\n", teaching_example(model))
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        byq.to_csv(os.path.join(a.out, "pd_by_quarter.csv"), index=False)
        pd.concat([loan_summary(r, book)[["scenario_id", "loan_id", "cum_pd_12q", "peak_pd_q", "peak_dsr",
                                          "peak_lvr", "sa2_code", "region_code"]] for r in res.values()]) \
            .to_csv(os.path.join(a.out, "pd_by_loan.csv"), index=False)
        lay.to_csv(os.path.join(a.out, "pd_layering.csv"))
        print("\nwrote", a.out)


if __name__ == "__main__":
    main()
