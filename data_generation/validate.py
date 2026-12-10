"""Sanity checks and a first-pass scenario sensitivity for the synthetic SA mortgage DB."""
import sqlite3, sys
import numpy as np, pandas as pd

db = sys.argv[1]; out = sys.argv[2]
con = sqlite3.connect(db)
d = pd.read_sql("select * from v_loan_book", con)
paths = pd.read_sql("select * from scenario_paths", con)
rp = pd.read_sql("select * from scenario_sa2_paths", con)
areas = pd.read_sql("select * from sa2_areas", con)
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

L.append("\n## SA2 geography\n")
by2 = d.groupby("sa2_code").agg(loans=("loan_id", "size"), median_value=("current_indexed_valuation", "median"),
                                mean_lvr=("current_lvr", "mean"),
                                arrears_30=("arrears_bucket", lambda x: (x >= 30).mean()))
qs = lambda s_, f=",.2f": f"{s_.quantile(.1):{f}} / {s_.median():{f}} / {s_.quantile(.9):{f}}"
L.append(f"{areas.sa2_code.nunique()} SA2s in the driver table, {by2.shape[0]} hold at least one loan. "
         f"Driver source: {areas.source.iloc[0]}.\n")
L.append("| Across SA2s (10th pct / median / 90th pct) | Value |\n|---|---|")
L.append(f"| Loans per SA2 | {by2.loans.quantile(.1):,.0f} / {by2.loans.median():,.0f} / {by2.loans.quantile(.9):,.0f} |")
L.append(f"| Median property value ($k) | {qs(by2.median_value / 1000, ',.0f')} |")
L.append(f"| Price relative to Adelaide median (driver) | {qs(areas.price_rel)} |")
L.append(f"| Unemployment rate now, % (driver) | {qs(areas.unemployment_rate_now)} |")
L.append(f"| HPI beta (driver) | {qs(areas.hpi_beta)} |")
L.append(f"| Mean current LVR | {qs(by2.mean_lvr)} |")

L.append("\n## SA4 rollup\n")
g = d.groupby("region_name").agg(loans=("loan_id", "size"), median_value=("current_indexed_valuation", "median"),
                                 median_balance=("current_balance", "median"), mean_lvr=("current_lvr", "mean"),
                                 arrears_30=("arrears_bucket", lambda x: (x >= 30).mean()))
L.append("| SA4 | Loans | Median value | Median balance | Mean LVR | 30+ arrears |\n|---|---|---|---|---|---|")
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
         "values move by each SA2's HPI path, and unemployment raises an income-loss probability scaled by each "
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
    reg = rp[(rp.scenario_id == s.scenario_id) & (rp.quarter == q)].set_index("sa2_code")
    hpi = d.sa2_code.map(reg.sa2_hpi_change_from_now)
    lvr = d.current_balance / (d.current_indexed_valuation * (1 + hpi))
    unemp = d.sa2_code.map(reg.sa2_unemployment_rate)
    p_loss = np.clip((unemp - base_unemp) / 100 * d.unemployment_sensitivity * 1.5, 0, 1)
    loss = u < p_loss
    stressed = (dsr > .40) | loss
    if s.scenario_id == "SEVERE":
        severe = pd.DataFrame({"sa2_code": d.sa2_code, "sa2_name": d.sa2_name, "bal": d.current_balance,
                               "hit": (stressed & (lvr > .9)) * d.current_balance})
    L.append(f"| {s.name} | {max_cash:.2f}% | {pct(pk.sa_hpi_change_from_now)} | {pk.sa_unemployment_rate:.1f}% | "
             f"{pct((dsr>.4).mean())} | {pct((lvr>1).mean())} | {pct(loss.mean())} | {pct((stressed & (lvr>.9)).mean())} |")

L.append("\n## Risk layering by suburb maturity\n")
L.append("SA2s split into five equal-loan groups by `maturity` (1 = young, recent-buyer suburbs; "
         "5 = established, older-owner suburbs). Risks that compound in a downturn should cluster in group 1.\n")
lay = d[["sa2_code", "primary_age", "first_home_buyer", "origination_year", "current_lvr", "current_balance"]].copy()
lay["maturity"] = d.sa2_code.map(areas.set_index("sa2_code").maturity)
lay["unemp"] = d.sa2_code.map(areas.set_index("sa2_code").unemployment_rate_now)
lay["group"] = pd.qcut(lay.maturity.rank(method="first"), 5, labels=[1, 2, 3, 4, 5])
lay["hit"] = severe.hit.values
lay = lay.groupby("group", observed=True).agg(
    loans=("sa2_code", "size"), age=("primary_age", "mean"), fhb=("first_home_buyer", "mean"),
    recent=("origination_year", lambda x: (x >= 2024).mean()), lvr=("current_lvr", "mean"),
    unemp=("unemp", "mean"), hit=("hit", "sum"), bal=("current_balance", "sum"))
L.append("| Maturity group | Loans | Mean age | First home buyers | Loans from 2024+ | Mean LVR | Local unemployment | Severe: stressed and LVR > 90% (share of balance) |\n|---|---|---|---|---|---|---|---|")
for gname, x in lay.iterrows():
    L.append(f"| {gname} | {int(x.loans):,} | {x.age:.0f} | {pct(x.fhb)} | {pct(x.recent)} | {x.lvr:.2f} | "
             f"{x.unemp:.1f}% | {pct(x.hit / x.bal)} |")

L.append("\n## Where the severe scenario bites: top 10 SA2s\n")
L.append("Share of each SA2's balance that is stressed (DSR > 40% or income loss) and LVR > 90% at the severe "
         "scenario's peak, SA2s with at least 100 loans.\n")
t = severe.groupby(["sa2_code", "sa2_name"]).agg(loans=("bal", "size"), bal=("bal", "sum"), hit=("hit", "sum"))
t = t[t.loans >= 100].assign(share=lambda x: x.hit / x.bal).sort_values("share", ascending=False).head(10)
L.append("| SA2 | Loans | Balance ($m) | Stressed share of balance |\n|---|---|---|---|")
for (code, name), x in t.iterrows():
    L.append(f"| {name} ({code}) | {int(x.loans):,} | {x.bal/1e6:,.1f} | {pct(x.share)} |")

open(out, "w").write("\n".join(L) + "\n")
print("\n".join(L))
