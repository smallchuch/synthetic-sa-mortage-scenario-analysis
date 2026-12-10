"""Sanity checks and a first-pass scenario sensitivity for the synthetic SA mortgage DB."""
import sqlite3, sys
import numpy as np, pandas as pd

db = sys.argv[1]; out = sys.argv[2]
con = sqlite3.connect(db)
d = pd.read_sql("select * from v_loan_book", con)
paths = pd.read_sql("select * from scenario_paths", con)
rp = pd.read_sql("select * from scenario_region_paths", con)
scen = pd.read_sql("select * from scenarios", con)

L = []
pct = lambda x: f"{100*x:.1f}%"
L.append("# Validation report: synthetic SA mortgage book\n")
L.append(f"As at {d.as_of_date.iloc[0]}. {len(d):,} loans, total balance ${d.current_balance.sum()/1e9:.2f}bn.\n")
L.append("## Portfolio profile\n")
rows = [
    ("Average / median current balance", f"${d.current_balance.mean():,.0f} / ${d.current_balance.median():,.0f}"),
    ("Median indexed property value", f"${d.current_indexed_valuation.median():,.0f}"),
    ("Investor share (by count)", pct((d.loan_purpose == 'Investor').mean())),
    ("Interest-only share", pct((d.repayment_type == 'Interest-only').mean())),
    ("Fixed-rate share", pct((d.rate_type == 'Fixed').mean())),
    ("Fixed loans expiring within 12 months", pct(((d.rate_type == 'Fixed') & (d.fixed_expiry_date <= '2027-11-30')).mean())),
    ("Average interest rate (variable / fixed)", f"{d[d.rate_type=='Variable'].interest_rate.mean():.2f}% / {d[d.rate_type=='Fixed'].interest_rate.mean():.2f}%"),
    ("First home buyers", pct(d.first_home_buyer.mean())),
    ("Mean current LVR", f"{d.current_lvr.mean():.2f}"),
    ("Current LVR > 80% / > 100%", f"{pct((d.current_lvr>.8).mean())} / {pct((d.current_lvr>1).mean())}"),
    ("Median gross DSR (repayment / gross income)", pct(d.dsr_gross.median())),
    ("DSR > 35%", pct((d.dsr_gross > .35).mean())),
    ("DTI >= 6", pct((d.dti >= 6).mean())),
    ("30+ days arrears / 90+ days arrears", f"{pct((d.arrears_bucket>=30).mean())} / {pct((d.arrears_bucket>=90).mean())}"),
    ("Hardship flag", pct(d.hardship_flag.mean())),
]
L.append("| Metric | Value |\n|---|---|")
L += [f"| {a} | {b} |" for a, b in rows]

L.append("\n## By region\n")
g = d.groupby("region_name").agg(loans=("loan_id", "size"), median_value=("current_indexed_valuation", "median"),
                                 median_balance=("current_balance", "median"), mean_lvr=("current_lvr", "mean"),
                                 arrears_30=("arrears_bucket", lambda x: (x >= 30).mean()))
L.append("| Region | Loans | Median value | Median balance | Mean LVR | 30+ arrears |\n|---|---|---|---|---|---|")
for r, x in g.iterrows():
    L.append(f"| {r} | {int(x.loans):,} | ${x.median_value:,.0f} | ${x.median_balance:,.0f} | {x.mean_lvr:.2f} | {pct(x.arrears_30)} |")

L.append("\n## By origination year\n")
g = d.groupby("origination_year").agg(loans=("loan_id", "size"), lvr=("current_lvr", "mean"),
                                      dsr=("dsr_gross", "median"), neg=("current_lvr", lambda x: (x > 1).mean()))
L.append("| Vintage | Loans | Mean LVR | Median DSR | LVR > 100% |\n|---|---|---|---|---|")
for y, x in g.iterrows():
    L.append(f"| {y} | {int(x.loans):,} | {x.lvr:.2f} | {pct(x.dsr)} | {pct(x.neg)} |")

# ---- first-pass static stress at scenario peak --------------------------------
L.append("\n## First-pass scenario sensitivity (static, at each scenario's peak quarter)\n")
L.append("Mechanical pass-through only: variable and expiring-fixed loans reprice by the cash-rate change, "
         "values move by the regional HPI path, and unemployment raises an income-loss probability scaled by each "
         "borrower's industry and employment sensitivity. No behavioural or cure modelling yet.\n")
L.append("| Scenario | Peak cash rate | Peak SA HPI | Peak SA unemp. | DSR > 40% | LVR > 100% | Income-loss share | Stressed (DSR>40% or income loss) and LVR>90% |\n|---|---|---|---|---|---|---|---|")
rng = np.random.default_rng(1)
u = rng.random(len(d))
base_unemp = 4.7
for s in scen.itertuples():
    p = paths[paths.scenario_id == s.scenario_id]
    q = s.quarters_to_peak
    pk = p[p.quarter == q].iloc[0]
    max_cash = p.cash_rate.max();
    dcash = max_cash - 4.85
    reprices = (d.rate_type == 'Variable') | (d.fixed_expiry_date <= pk.period[:4] + "-12-31")
    new_rate = np.where(reprices, np.where(d.rate_type == 'Fixed', d.revert_variable_rate, d.interest_rate) + dcash, d.interest_rate)
    n_rem = d.remaining_term_months.values
    r = new_rate / 1200
    pmt = np.where(d.repayment_type == 'Interest-only', d.current_balance * r,
                   d.current_balance * r / (1 - (1 + r) ** (-n_rem)))
    dsr = pmt * 12 / d.gross_income_current
    reg = rp[(rp.scenario_id == s.scenario_id) & (rp.quarter == q)].set_index("region_code")
    hpi = d.region_code.map(reg.region_hpi_change_from_now)
    lvr = d.current_balance / (d.current_indexed_valuation * (1 + hpi))
    unemp = d.region_code.map(reg.region_unemployment_rate)
    p_loss = np.clip((unemp - base_unemp) / 100 * d.unemployment_sensitivity * 1.5, 0, 1)
    loss = u < p_loss
    stressed = (dsr > .40) | loss
    L.append(f"| {s.name} | {max_cash:.2f}% | {pct(pk.sa_hpi_change_from_now)} | {pk.sa_unemployment_rate:.1f}% | "
             f"{pct((dsr>.4).mean())} | {pct((lvr>1).mean())} | {pct(loss.mean())} | {pct((stressed & (lvr>.9)).mean())} |")

open(out, "w").write("\n".join(L) + "\n")
print("\n".join(L))
