"""
Synthetic South Australian mortgage book generator.

Produces a fully synthetic (no real people) loan-level mortgage portfolio for
scenario analysis (rate shocks, house price falls, unemployment stress) and
writes it to a SQLite database plus CSVs.

Calibration anchors (approximate, public sources, Dec 2026):
  - RBA cash rate 4.85% after five 25bp hikes in 2026 (from 3.60%).
  - SA unemployment 4.7% (Sep 2026, Jobs and Skills Australia dashboard).
  - Capital city dwelling values down ~7-8% from a March 2026 peak; Adelaide
    falling across virtually all suburbs (Cotality via InDaily, Nov 2026).
  - Adelaide repayments ~57.5% of median household income (Domain, Nov 2026).
All parameters are in the CONFIG block and are meant to be tuned.

Geography: every loan sits in an ABS SA2 (suburb-sized area). The SA2's own
price level, house-price sensitivity and unemployment rate (from
output/sa2_areas.csv, built by build_sa2_areas.py) drive the loan. SA4 is kept
only as a rollup and as the calibration anchor the SA2 drivers average to.

Usage (from the repo root, after build_sa2_areas.py):
  python data_generation/generate_sa_mortgages.py [--n 50000] [--seed 20261210]
      [--sa2-areas output/sa2_areas.csv] [--out output]
"""
import argparse
import os
import sqlite3
from datetime import date

import numpy as np
import pandas as pd

# ----------------------------------------------------------------------------
# CONFIG
# ----------------------------------------------------------------------------
AS_OF = date(2026, 11, 30)
CASH_RATE_NOW = 4.85
SA_UNEMPLOYMENT_NOW = 4.7
ADELAIDE_MEDIAN_DWELLING_NOW = 820_000  # assumption; tune to latest Cotality

# SA4 calibration anchors: share of loans, price relative to Adelaide median,
# house-price beta (sensitivity to state HPI shock), unemployment now.
# The SA2 drivers in sa2_areas.csv are drawn so their dwelling-weighted SA4
# averages equal these values; the loan book itself is driven at SA2 level.
REGIONS = pd.DataFrame([
    # code, name, share, price_rel, hpi_beta, unemp_now, metro
    (401, "Adelaide - Central and Hills", 0.17, 1.40, 0.90, 3.9, 1),
    (402, "Adelaide - North",             0.27, 0.78, 1.15, 6.0, 1),
    (403, "Adelaide - South",             0.22, 1.00, 1.00, 4.2, 1),
    (404, "Adelaide - West",              0.14, 1.05, 1.00, 4.6, 1),
    (405, "Barossa - Yorke - Mid North",  0.07, 0.58, 1.10, 4.8, 0),
    (406, "South Australia - Outback",    0.03, 0.42, 1.30, 5.6, 0),
    (407, "South Australia - South East", 0.10, 0.60, 1.10, 4.5, 0),
], columns=["region_code", "region_name", "loan_share", "price_rel",
            "hpi_beta", "unemployment_rate_now", "is_metro"])

# Adelaide dwelling price index by year-end (2026-11 = 1.00), approximate shape.
HPI_POINTS = {2015: 0.47, 2016: 0.48, 2017: 0.50, 2018: 0.51, 2019: 0.51,
              2020: 0.55, 2021: 0.67, 2022: 0.75, 2023: 0.82, 2024: 0.94,
              2025: 1.04, 2026.2: 1.07, 2026.9: 1.00}
# RBA cash rate by year (approximate path).
CASH_POINTS = {2015: 2.00, 2016: 1.50, 2017: 1.50, 2018: 1.50, 2019: 0.75,
               2020: 0.10, 2021: 0.10, 2022.3: 0.10, 2022.9: 3.10,
               2023.9: 4.35, 2024.9: 4.35, 2025.9: 3.60, 2026.1: 3.85,
               2026.3: 4.10, 2026.4: 4.35, 2026.7: 4.60, 2026.85: 4.85,
               2026.95: 4.85}
# Weight of each origination year in the surviving book.
VINTAGE_WEIGHTS = {2016: .03, 2017: .035, 2018: .04, 2019: .05, 2020: .07,
                   2021: .12, 2022: .11, 2023: .10, 2024: .13, 2025: .17,
                   2026: .145}
# How SA2 maturity (sd units, from sa2_areas) shapes who borrows where.
# Evidence: Census 2021, Burnside median age 44 / 43% owned outright vs
# Playford 33 / 20% (see build_sa2_areas.py). Sizes are judgement calls.
MATURITY_AGE_YEARS = 3.5     # borrower age shift per sd
MATURITY_VINTAGE_TILT = 0.35  # log-weight shift per sd per 5 years of vintage: mature -> older loans
MATURITY_FHB = -0.5          # log-odds-ish multiplier on first-home-buyer probability per sd
MATURITY_LVR = -0.05         # log shift of non-FHB origination LVR per sd

# Share of new lending on fixed rate by origination year.
FIXED_SHARE = {2016: .15, 2017: .15, 2018: .15, 2019: .2, 2020: .35,
               2021: .45, 2022: .2, 2023: .05, 2024: .06, 2025: .1, 2026: .12}
APRA_BUFFER = {y: (2.5 if y < 2022 else 3.0) for y in range(2015, 2027)}

INDUSTRIES = pd.DataFrame([
    # name, share of borrowers, unemployment beta (relative sensitivity)
    ("Health care and social assistance", 0.17, 0.5),
    ("Education and training",            0.09, 0.4),
    ("Public administration and safety",  0.08, 0.3),
    ("Construction",                      0.10, 1.8),
    ("Manufacturing (incl. defence)",     0.08, 1.3),
    ("Retail trade",                      0.08, 1.4),
    ("Professional and technical",        0.09, 0.9),
    ("Accommodation and food",            0.04, 2.0),
    ("Agriculture, forestry and fishing", 0.04, 1.2),
    ("Mining",                            0.02, 1.5),
    ("Transport and logistics",           0.05, 1.2),
    ("Financial and insurance",           0.04, 0.8),
    ("Other services",                    0.12, 1.0),
], columns=["industry", "share", "unemployment_beta"])

# Scenario definitions: quarterly shocks over 12 quarters (Q1 = Dec 2026 qtr).
SCENARIOS = [
    # id, name, description, peak cash delta (bp), peak HPI fall, peak unemp, quarters to peak
    ("BASE", "Baseline", "Cash rate holds then eases from mid-2027; prices bottom ~3% lower; unemployment drifts to 5.0%.", -50, -0.03, 5.0, 6),
    ("RATE_100", "Rates +100bp", "Further RBA tightening of 100bp over 4 quarters, prices and jobs as baseline.", 100, -0.05, 5.2, 4),
    ("RATE_200", "Rates +200bp", "Inflation shock: 200bp of further hikes over 6 quarters.", 200, -0.10, 5.6, 6),
    ("HPI_15", "House prices -15%", "SA dwelling values fall 15% peak to trough over 8 quarters; rates on hold.", 0, -0.15, 5.3, 8),
    ("HPI_30", "House prices -30%", "Severe correction: SA dwelling values fall 30% over 10 quarters.", 0, -0.30, 6.0, 10),
    ("UNEMP_8", "Unemployment 8%", "Labour market shock: SA unemployment rises to 8% over 6 quarters; rates cut 150bp.", -150, -0.12, 8.0, 6),
    ("SEVERE", "Severe combined downturn", "APRA-style stress: unemployment 10%, prices -35%, rates +100bp first then cut.", 100, -0.35, 10.0, 8),
]


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
def interp(points, t):
    xs = np.array(sorted(points))
    ys = np.array([points[x] for x in xs])
    return np.interp(t, xs, ys)


def frac_year(d):
    return d.year + (d.month - 0.5) / 12.0


def annuity(principal, annual_rate_pct, n_months):
    r = annual_rate_pct / 1200.0
    n = np.maximum(n_months, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        pmt = np.where(r > 0, principal * r / (1 - (1 + r) ** (-n)), principal / n)
    return pmt


def balance_after(principal, annual_rate_pct, n_total, k_paid):
    """Outstanding P&I balance after k_paid payments at a constant rate."""
    r = annual_rate_pct / 1200.0
    pmt = annuity(principal, annual_rate_pct, n_total)
    g = (1 + r) ** k_paid
    return np.maximum(principal * g - pmt * (g - 1) / np.where(r > 0, r, 1), 0)


def month_diff(y1, m1, y2, m2):
    return (y2 - y1) * 12 + (m2 - m1)


# ----------------------------------------------------------------------------
# generator
# ----------------------------------------------------------------------------
def sa2_loan_probs(sa2_areas):
    """P(loan in SA2) = SA4 loan share x SA2's share of the SA4's dwellings."""
    a = sa2_areas.sort_values("sa2_code").merge(REGIONS[["region_code", "loan_share"]], left_on="sa4_code", right_on="region_code")
    within = a.dwelling_weight / a.groupby("sa4_code").dwelling_weight.transform("sum")
    p = (a.loan_share * within).to_numpy(float)
    return a, p / p.sum()


def generate(n, seed, sa2_areas):
    rng = np.random.default_rng(seed)
    now_t = frac_year(AS_OF)
    hpi_now = interp(HPI_POINTS, now_t)

    # --- location first: the SA2 shapes everything else -------------------------
    # Each loan is placed in an SA2; `reg` then carries that SA2's own drivers.
    areas, p_sa2 = sa2_loan_probs(sa2_areas)
    reg_idx = rng.choice(len(areas), size=n, p=p_sa2)
    reg = areas.iloc[reg_idx].reset_index(drop=True)
    mat = reg.maturity.to_numpy(float)

    # --- origination dates: established suburbs hold older loans -------------
    years = np.array(list(VINTAGE_WEIGHTS))
    w = np.array(list(VINTAGE_WEIGHTS.values()))
    tilt = np.exp(-MATURITY_VINTAGE_TILT * mat[:, None] * (years[None, :] - 2021) / 5)
    pv = w[None, :] * tilt
    cdf = np.cumsum(pv / pv.sum(axis=1, keepdims=True), axis=1)
    oy = years[np.minimum((rng.random(n)[:, None] > cdf).sum(axis=1), len(years) - 1)]
    max_month = np.where(oy == AS_OF.year, AS_OF.month - 1, 12)
    om = 1 + np.floor(rng.random(n) * max_month).astype(int)
    od = rng.integers(1, 29, n)
    orig_t = oy + (om - 0.5) / 12
    seasoning = month_diff(oy, om, AS_OF.year, AS_OF.month)

    # --- dwelling, purpose ---------------------------------------------------
    is_metro = reg.is_metro.values == 1
    p_unit = np.where(is_metro, 0.22, 0.06)
    dwelling = np.where(rng.random(n) < p_unit, "Unit/Apartment",
                        np.where(rng.random(n) < 0.12, "Townhouse", "House"))
    dw_mult = np.select([dwelling == "Unit/Apartment", dwelling == "Townhouse"], [0.62, 0.82], 1.0)

    purpose = np.where(rng.random(n) < 0.29, "Investor", "Owner-occupier")
    inv = purpose == "Investor"
    fhb_tilt = np.exp(MATURITY_FHB * mat)
    p_fhb = np.where(oy >= 2020, 0.33, 0.25) * fhb_tilt / fhb_tilt.mean()  # keeps the state FHB share
    fhb = (~inv) & (rng.random(n) < np.clip(p_fhb, 0, 0.75))

    # --- property values -----------------------------------------------------
    hpi_orig = interp(HPI_POINTS, orig_t)
    fhb_mult = np.where(fhb, 0.82, 1.0)
    idio = rng.lognormal(0, 0.32, n)
    val_now_base = ADELAIDE_MEDIAN_DWELLING_NOW * reg.price_rel.values * dw_mult * fhb_mult * idio
    orig_value = val_now_base * hpi_orig / hpi_now
    # local drift since origination (property-specific appreciation noise)
    drift = rng.normal(0, 0.035 * np.sqrt(np.maximum(seasoning, 1) / 12))
    reg_beta = reg.hpi_beta.values
    growth = (hpi_now / hpi_orig) ** reg_beta * np.exp(drift)
    current_value = orig_value * growth
    orig_value = np.round(orig_value, -3)
    current_value = np.round(current_value, -3)

    # --- LVR at origination ---------------------------------------------------
    u = rng.random(n)
    lvr_o = np.where(
        fhb,
        np.select([u < 0.15, u < 0.45, u < 0.75], [rng.uniform(.6, .8, n), rng.uniform(.8, .9, n), rng.uniform(.9, .95, n)], rng.uniform(.95, .98, n)),
        np.select([u < 0.30, u < 0.72, u < 0.90], [rng.uniform(.3, .6, n), rng.uniform(.6, .8, n), rng.uniform(.8, .9, n)], rng.uniform(.9, .95, n)),
    )
    lvr_o = np.where(fhb, lvr_o, np.clip(lvr_o * np.exp(MATURITY_LVR * mat), 0.2, 0.95))
    lvr_o = np.where(inv, np.minimum(lvr_o, 0.90), lvr_o)
    orig_balance = np.round(orig_value * lvr_o, -2)
    lmi = lvr_o > 0.80
    fhb_guarantee = fhb & (lvr_o > 0.80) & (oy >= 2020) & (rng.random(n) < 0.45)
    lmi = lmi & ~fhb_guarantee

    # --- loan terms ------------------------------------------------------------
    term_years = np.where(rng.random(n) < 0.92, 30, rng.choice([20, 25], n))
    term_m = term_years * 12
    io_p = np.where(inv, 0.28, 0.05)
    io_orig = rng.random(n) < io_p
    io_years = rng.choice([1, 2, 3, 5], n, p=[.1, .2, .2, .5])
    io_end_m = io_years * 12
    io_now = io_orig & (seasoning < io_end_m)
    repayment_type = np.where(io_now, "Interest-only", "Principal and interest")

    fixed_share = np.vectorize(FIXED_SHARE.get)(oy)
    fixed_orig = rng.random(n) < fixed_share
    fixed_years = rng.choice([1, 2, 3, 4, 5], n, p=[.15, .3, .3, .1, .15])
    fixed_now = fixed_orig & (seasoning < fixed_years * 12)
    fixed_expiry_month_index = (oy * 12 + om - 1) + fixed_years * 12
    fixed_expiry = np.where(
        fixed_now,
        pd.Series([f"{m // 12:04d}-{m % 12 + 1:02d}-01" for m in fixed_expiry_month_index]),
        None)
    io_expiry_idx = (oy * 12 + om - 1) + io_end_m
    io_expiry = np.where(io_now, pd.Series([f"{m // 12:04d}-{m % 12 + 1:02d}-01" for m in io_expiry_idx]), None)

    # --- interest rates --------------------------------------------------------
    cash_orig = interp(CASH_POINTS, orig_t)
    spread = 1.85 + np.where(inv, 0.30, 0) + np.where(io_now, 0.35, 0) \
        + np.where(lvr_o > 0.9, 0.15, 0) + np.minimum(seasoning, 60) * 0.002 \
        + rng.normal(0, 0.18, n)
    # Front-book loans get sharper pricing; back book pays a little more (loyalty tax).
    variable_rate_now = CASH_RATE_NOW + spread - np.where(seasoning < 18, 0.25, 0)
    fixed_rate_orig = np.clip(cash_orig + 1.6 + np.where(inv, 0.25, 0) + rng.normal(0, 0.2, n), 1.79, 8.5)
    rate_now = np.where(fixed_now, fixed_rate_orig, variable_rate_now)
    rate_type = np.where(fixed_now, "Fixed", "Variable")
    # rate that will apply on fixed expiry (revert): current variable for that profile
    revert_rate = variable_rate_now + 0.25

    # --- balance amortisation ---------------------------------------------------
    avg_cash = np.array([np.mean(interp(CASH_POINTS, np.linspace(a, now_t, 12))) for a in orig_t])
    avg_rate = np.where(fixed_now, fixed_rate_orig, avg_cash + 2.1 + np.where(inv, .3, 0))
    io_months_paid = np.where(io_orig, np.minimum(seasoning, io_end_m), 0)
    pi_months_paid = np.maximum(seasoning - io_months_paid, 0)
    pi_term = term_m - io_months_paid
    sched_balance = np.where(
        pi_months_paid > 0,
        balance_after(orig_balance, avg_rate, pi_term, pi_months_paid),
        orig_balance)
    # some borrowers ahead of schedule (extra repayments); stronger for OO and older loans
    ahead = rng.beta(1.2, 6, n) * np.minimum(seasoning / 120, 1) * np.where(inv, 0.4, 1.0)
    current_balance = np.round(np.maximum(sched_balance * (1 - ahead), 0), 2)
    # a few near-paid-off loans: keep a floor so the book is "live"
    current_balance = np.maximum(current_balance, np.round(orig_balance * 0.02, 2))
    remaining_term_m = np.maximum(term_m - seasoning, 1)

    # offset / redraw
    has_offset = rng.random(n) < np.where(inv, 0.35, 0.45)
    offset_bal = np.where(has_offset, np.round(current_balance * rng.beta(0.8, 6, n), 2), 0.0)
    redraw_bal = np.round(np.where(~has_offset, (orig_balance * ahead) * rng.uniform(0.3, 1, n), 0), 2)

    # --- scheduled repayment now ------------------------------------------------
    io_remaining = np.where(io_now, io_end_m - seasoning, 0)
    sched_pmt = np.where(
        io_now,
        current_balance * rate_now / 1200,
        annuity(current_balance, rate_now, remaining_term_m))
    sched_pmt = np.round(sched_pmt, 2)

    # --- borrowers -----------------------------------------------------------------
    num_borrowers = np.where(rng.random(n) < np.where(fhb, 0.55, 0.62), 2, 1)
    age = np.clip(np.round(rng.normal(np.where(fhb, 31, np.where(inv, 45, 40)) + MATURITY_AGE_YEARS * mat, 8))
                  + seasoning / 12, 20, 80).astype(int)
    dependants = rng.choice([0, 1, 2, 3, 4], n, p=[.42, .2, .24, .1, .04])

    # income at origination from loan-to-income, constrained by serviceability buffer
    lti = np.clip(rng.lognormal(np.log(4.6), 0.28, n), 1.5, 8.0)
    income_orig = orig_balance / lti
    assess_rate = np.maximum(cash_orig + 2.1 + np.vectorize(APRA_BUFFER.get)(oy), 5.25)
    assess_pmt = annuity(orig_balance, assess_rate, term_m)
    # ensure assessed repayments <= ~52% of gross income at origination (proxy for net-surplus / HEM test)
    min_income = assess_pmt * 12 / 0.52
    income_orig = np.maximum(income_orig, min_income * rng.uniform(1.0, 1.10, n))
    income_orig = np.maximum(income_orig, np.where(num_borrowers == 2, 70_000, 45_000))
    wage_growth = np.exp(rng.normal(0.03, 0.02, n) * seasoning / 12)
    income_now = np.round(income_orig * wage_growth, -2)
    income_orig = np.round(income_orig, -2)

    emp_type = rng.choice(["PAYG full-time", "PAYG part-time", "Self-employed", "Casual/contract"],
                          n, p=[.66, .10, .14, .10])
    ind_idx = rng.choice(len(INDUSTRIES), n, p=INDUSTRIES.share / INDUSTRIES.share.sum())
    industry = INDUSTRIES.industry.values[ind_idx]
    ind_beta = INDUSTRIES.unemployment_beta.values[ind_idx]
    emp_beta = ind_beta * np.select([emp_type == "Casual/contract", emp_type == "Self-employed",
                                     emp_type == "PAYG part-time"], [1.6, 1.3, 1.2], 1.0)

    other_debt = np.round(np.where(rng.random(n) < 0.55, rng.lognormal(np.log(18_000), 0.9, n), 0), -2)
    rental_income = np.where(inv, np.round(current_value * rng.uniform(0.035, 0.05, n), -2), 0)
    credit_score = np.clip(np.round(rng.normal(780, 110, n)), 300, 1200).astype(int)  # Equifax-style 0-1200
    savings_buffer = np.round(rng.lognormal(np.log(15_000), 1.1, n), -2)

    # --- derived risk metrics -----------------------------------------------------
    net_balance = np.maximum(current_balance - offset_bal, 0)
    lvr_now = current_balance / current_value
    dti = (current_balance + other_debt) / income_now
    dsr = sched_pmt * 12 / income_now  # gross debt servicing ratio
    months_buffer = (offset_bal + redraw_bal + savings_buffer) / np.maximum(sched_pmt, 1)

    # --- arrears status (calibrated to ~1.3% 30+ and ~0.7% 90+) ------------------
    z = (-4.0 + 6.0 * np.maximum(dsr - 0.30, 0) + 1.8 * np.maximum(lvr_now - 0.8, 0)
         + 0.5 * (emp_type == "Self-employed") + 0.6 * (emp_type == "Casual/contract")
         - 0.004 * (credit_score - 780) + 0.25 * (reg.unemployment_rate_now.values - 4.7)
         - 0.35 * np.log1p(months_buffer))
    p_arrears = 1 / (1 + np.exp(-z))
    in_arrears = rng.random(n) < p_arrears
    bucket = np.where(in_arrears, rng.choice([30, 60, 90, 180], n, p=[.35, .15, .3, .2]), 0)
    days_past_due = np.where(bucket > 0, bucket + rng.integers(0, 30, n), 0)
    hardship = (bucket == 0) & (rng.random(n) < p_arrears * 0.8)

    loan_ids = np.array([f"L{i:07d}" for i in range(1, n + 1)])
    bor_ids = np.array([f"B{i:07d}" for i in range(1, n + 1)])
    prop_ids = np.array([f"P{i:07d}" for i in range(1, n + 1)])
    orig_date = [f"{y:04d}-{m:02d}-{d:02d}" for y, m, d in zip(oy, om, od)]
    postcode = synth_postcodes(rng, reg.region_code.values)

    borrowers = pd.DataFrame({
        "borrower_id": bor_ids, "num_borrowers": num_borrowers, "primary_age": age,
        "dependants": dependants, "employment_type": emp_type, "industry": industry,
        "unemployment_sensitivity": np.round(emp_beta, 2),
        "gross_income_at_origination": income_orig, "gross_income_current": income_now,
        "rental_income_annual": rental_income, "other_debt_balance": other_debt,
        "liquid_savings": savings_buffer, "credit_score": credit_score,
        "first_home_buyer": fhb.astype(int),
    })
    properties = pd.DataFrame({
        "property_id": prop_ids, "sa2_code": reg.sa2_code.values, "region_code": reg.region_code.values,
        "postcode": postcode,
        "dwelling_type": dwelling, "valuation_at_origination": orig_value,
        "valuation_date_origination": orig_date, "current_indexed_valuation": current_value,
    })
    loans = pd.DataFrame({
        "loan_id": loan_ids, "borrower_id": bor_ids, "property_id": prop_ids,
        "origination_date": orig_date, "origination_year": oy, "seasoning_months": seasoning,
        "loan_purpose": purpose, "original_balance": orig_balance,
        "current_balance": current_balance, "offset_balance": offset_bal,
        "redraw_available": redraw_bal, "original_term_months": term_m,
        "remaining_term_months": remaining_term_m, "repayment_type": repayment_type,
        "io_expiry_date": io_expiry, "rate_type": rate_type, "fixed_expiry_date": fixed_expiry,
        "interest_rate": np.round(rate_now, 2), "revert_variable_rate": np.round(revert_rate, 2),
        "assessment_rate_at_origination": np.round(assess_rate, 2),
        "scheduled_monthly_repayment": sched_pmt, "lmi_insured": lmi.astype(int),
        "home_guarantee_scheme": fhb_guarantee.astype(int),
        "lvr_at_origination": np.round(lvr_o, 4), "current_lvr": np.round(lvr_now, 4),
        "dti": np.round(dti, 2), "dsr_gross": np.round(dsr, 4),
        "months_of_buffer": np.round(months_buffer, 1),
        "days_past_due": days_past_due, "arrears_bucket": bucket,
        "hardship_flag": hardship.astype(int),
        "as_of_date": AS_OF.isoformat(),
    })
    return loans, borrowers, properties


def synth_postcodes(rng, region_codes):
    ranges = {401: (5000, 5160), 402: (5106, 5121), 403: (5039, 5173), 404: (5007, 5025),
              405: (5350, 5583), 406: (5600, 5733), 407: (5250, 5291)}
    out = np.empty(len(region_codes), dtype=int)
    for code, (lo, hi) in ranges.items():
        m = region_codes == code
        out[m] = rng.integers(lo, hi + 1, m.sum())
    return out


def scenario_tables(sa2_areas):
    scen = pd.DataFrame(SCENARIOS, columns=["scenario_id", "name", "description",
                                            "peak_cash_rate_change_bp", "peak_sa_hpi_change",
                                            "peak_sa_unemployment_rate", "quarters_to_peak"])
    rows = []
    for s in scen.itertuples():
        for q in range(1, 13):
            ramp = min(q / s.quarters_to_peak, 1.0)
            # partial recovery after peak for prices and unemployment
            after = max(q - s.quarters_to_peak, 0)
            if s.scenario_id == "SEVERE":
                # +100bp in first 3 quarters, then cut 250bp by q10
                cash_delta = 100 * min(q / 3, 1) - 250 * min(max(q - 3, 0) / 7, 1)
            else:
                cash_delta = s.peak_cash_rate_change_bp * ramp
            hpi = s.peak_sa_hpi_change * ramp * (1 - 0.04 * after)
            unemp = SA_UNEMPLOYMENT_NOW + (s.peak_sa_unemployment_rate - SA_UNEMPLOYMENT_NOW) * ramp * (1 - 0.05 * after)
            yq = 2026 * 4 + 3 + q  # q1 = 2026Q4 + 1? -> label below
            rows.append({"scenario_id": s.scenario_id, "quarter": q,
                         "period": f"{(yq) // 4}Q{(yq) % 4 + 1}",
                         "cash_rate": round(max(CASH_RATE_NOW + cash_delta / 100, 0.10), 2),
                         "sa_hpi_change_from_now": round(hpi, 4),
                         "sa_unemployment_rate": round(unemp, 2)})
    paths = pd.DataFrame(rows)
    # SA2 paths: local HPI = state HPI x SA2 beta; local unemployment keeps its
    # gap to the state rate, scaled up in proportion as the state rate rises.
    a = sa2_areas[["sa2_code", "hpi_beta", "unemployment_rate_now"]]
    g = paths[["scenario_id", "quarter", "sa_hpi_change_from_now", "sa_unemployment_rate"]].merge(a, how="cross")
    sa2_paths = pd.DataFrame({
        "scenario_id": g.scenario_id, "quarter": g.quarter, "sa2_code": g.sa2_code,
        "sa2_hpi_change_from_now": (g.sa_hpi_change_from_now * g.hpi_beta).round(4),
        "sa2_unemployment_rate": (g.sa_unemployment_rate + (g.unemployment_rate_now - SA_UNEMPLOYMENT_NOW)
                                  * (g.sa_unemployment_rate / SA_UNEMPLOYMENT_NOW)).round(2),
    })
    return scen, paths, sa2_paths


def write_outputs(out, loans, borrowers, properties, sa2_areas):
    os.makedirs(out, exist_ok=True)
    scen, paths, sa2_paths = scenario_tables(sa2_areas)
    industries = INDUSTRIES.rename(columns={"share": "borrower_share"})
    tables = {"regions": REGIONS, "sa2_areas": sa2_areas, "industries": industries, "borrowers": borrowers,
              "properties": properties, "loans": loans, "scenarios": scen,
              "scenario_paths": paths, "scenario_sa2_paths": sa2_paths}
    db = os.path.join(out, "sa_mortgages.sqlite")
    if os.path.exists(db):
        os.remove(db)
    con = sqlite3.connect(db)
    con.executescript(SCHEMA_SQL)
    for name, df in tables.items():
        df.to_sql(name, con, if_exists="append", index=False)
        os.makedirs(os.path.join(out, "csv"), exist_ok=True)
        df.to_csv(os.path.join(out, "csv", f"{name}.csv"), index=False)
    con.executescript(VIEWS_SQL)
    con.commit()
    con.close()
    return db, tables


SCHEMA_SQL = """
CREATE TABLE regions (region_code INTEGER PRIMARY KEY, region_name TEXT, loan_share REAL,
  price_rel REAL, hpi_beta REAL, unemployment_rate_now REAL, is_metro INTEGER);
CREATE TABLE sa2_areas (sa2_code TEXT PRIMARY KEY, sa2_name TEXT,
  sa4_code INTEGER REFERENCES regions(region_code), sa2_lat REAL, sa2_lon REAL, dwelling_weight REAL,
  price_rel REAL, hpi_beta REAL, unemployment_rate_now REAL, maturity REAL, is_metro INTEGER, source TEXT);
CREATE TABLE industries (industry TEXT PRIMARY KEY, borrower_share REAL, unemployment_beta REAL);
CREATE TABLE borrowers (borrower_id TEXT PRIMARY KEY, num_borrowers INTEGER, primary_age INTEGER,
  dependants INTEGER, employment_type TEXT, industry TEXT REFERENCES industries(industry),
  unemployment_sensitivity REAL, gross_income_at_origination REAL, gross_income_current REAL,
  rental_income_annual REAL, other_debt_balance REAL, liquid_savings REAL, credit_score INTEGER,
  first_home_buyer INTEGER);
CREATE TABLE properties (property_id TEXT PRIMARY KEY, sa2_code TEXT NOT NULL REFERENCES sa2_areas(sa2_code),
  region_code INTEGER REFERENCES regions(region_code),
  postcode INTEGER, dwelling_type TEXT, valuation_at_origination REAL, valuation_date_origination TEXT,
  current_indexed_valuation REAL);
CREATE TABLE loans (loan_id TEXT PRIMARY KEY, borrower_id TEXT REFERENCES borrowers(borrower_id),
  property_id TEXT REFERENCES properties(property_id), origination_date TEXT, origination_year INTEGER,
  seasoning_months INTEGER, loan_purpose TEXT, original_balance REAL, current_balance REAL,
  offset_balance REAL, redraw_available REAL, original_term_months INTEGER, remaining_term_months INTEGER,
  repayment_type TEXT, io_expiry_date TEXT, rate_type TEXT, fixed_expiry_date TEXT, interest_rate REAL,
  revert_variable_rate REAL, assessment_rate_at_origination REAL, scheduled_monthly_repayment REAL,
  lmi_insured INTEGER, home_guarantee_scheme INTEGER, lvr_at_origination REAL, current_lvr REAL,
  dti REAL, dsr_gross REAL, months_of_buffer REAL, days_past_due INTEGER, arrears_bucket INTEGER,
  hardship_flag INTEGER, as_of_date TEXT);
CREATE TABLE scenarios (scenario_id TEXT PRIMARY KEY, name TEXT, description TEXT,
  peak_cash_rate_change_bp REAL, peak_sa_hpi_change REAL, peak_sa_unemployment_rate REAL,
  quarters_to_peak INTEGER);
CREATE TABLE scenario_paths (scenario_id TEXT REFERENCES scenarios(scenario_id), quarter INTEGER,
  period TEXT, cash_rate REAL, sa_hpi_change_from_now REAL, sa_unemployment_rate REAL,
  PRIMARY KEY (scenario_id, quarter));
CREATE TABLE scenario_sa2_paths (scenario_id TEXT, quarter INTEGER, sa2_code TEXT,
  sa2_hpi_change_from_now REAL, sa2_unemployment_rate REAL,
  PRIMARY KEY (scenario_id, quarter, sa2_code));
CREATE INDEX ix_loans_borrower ON loans(borrower_id);
CREATE INDEX ix_loans_property ON loans(property_id);
CREATE INDEX ix_props_region ON properties(region_code);
CREATE INDEX ix_props_sa2 ON properties(sa2_code);
"""

VIEWS_SQL = """
CREATE VIEW v_loan_book AS
SELECT l.*, b.num_borrowers, b.primary_age, b.employment_type, b.industry, b.unemployment_sensitivity,
       b.gross_income_current, b.rental_income_annual, b.other_debt_balance, b.liquid_savings,
       b.credit_score, b.first_home_buyer, p.sa2_code, s.sa2_name, s.sa2_lat, s.sa2_lon,
       p.region_code, r.region_name, p.postcode, p.dwelling_type,
       p.valuation_at_origination, p.current_indexed_valuation
FROM loans l JOIN borrowers b USING (borrower_id) JOIN properties p USING (property_id)
JOIN sa2_areas s USING (sa2_code) JOIN regions r USING (region_code);
"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50_000)
    ap.add_argument("--seed", type=int, default=20261210)
    ap.add_argument("--sa2-areas", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output", "sa2_areas.csv"),
                    help="SA2 driver table from build_sa2_areas.py")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output"))
    a = ap.parse_args()
    sa2_areas = pd.read_csv(a.sa2_areas, dtype={"sa2_code": str})
    loans, borrowers, properties = generate(a.n, a.seed, sa2_areas)
    db, _ = write_outputs(a.out, loans, borrowers, properties, sa2_areas)
    print("wrote", db, len(loans), "loans")
