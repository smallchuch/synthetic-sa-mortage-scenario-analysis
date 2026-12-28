"""Build docs/interview/mortgage_stress_test.xlsx: the engine's core chain as live Excel formulas.

You do not need this file to use the workbook. It exists so the workbook can be rebuilt when a
setting changes, and so the claim "the spreadsheet matches the Python engine" can be checked.

    pip install xlsxwriter openpyxl          (extra to requirements.txt)
    python docs/interview/build_workbook.py          build, then check against the engine
    python docs/interview/build_workbook.py --check  also check every scenario and experiment (~1 min)

It needs LibreOffice (`soffice`) to work out the formula results that are stored in the file, so
that previews and Protected View show numbers. Excel recalculates them itself.

The settings come from the stress_engine/*_config.json files. The 20 loans come from the synthetic
book. The PD intercept is the one solved on the full 50,000-loan book.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np
import pandas as pd
import xlsxwriter
from openpyxl import load_workbook
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
from dashboard.first_run import build_database  # noqa: E402
from stress_engine import challenge as ch  # noqa: E402
from stress_engine import expected_loss as el  # noqa: E402
from stress_engine import pd_model as pdm  # noqa: E402
from stress_engine import scenarios as sc  # noqa: E402

DB = os.path.join(ROOT, "output", "sa_mortgages.sqlite")
OUT = os.path.join(HERE, "mortgage_stress_test.xlsx")
H = 12  # quarters

SAMPLE = {
    "L0006789": "New owner-occupier in a weak job market",
    "L0000001": "Ordinary five-year-old loan",
    "L0000130": "First home buyer, thin equity, insured (LMI)",
    "L0000131": "First home buyer on the Home Guarantee Scheme",
    "L0008115": "Investor unit, interest-only ends Jan 2028",
    "L0001615": "Fixed rate ends Oct 2027, very price-sensitive area",
    "L0000038": "Old loan, tiny LVR",
    "L0002295": "Self-employed investor, townhouse, no insurance",
    "L0000413": "Casual worker with some equity",
    "L0000667": "Investor with a large offset account",
    "L0001488": "Half-paid-off home, part-time income",
    "L0001170": "Already 30 days behind today",
    "L0000010": "Ordinary: near half paid off",
    "L0012199": "Investor with plenty of equity",
    "L0016258": "Ordinary: seven years old, low LVR",
    "L0020491": "Ordinary: under half the home's value owed",
    "L0024629": "Townhouse on a fixed rate, good equity",
    "L0028815": "Investor, about half the value owed",
    "L0033008": "Ordinary: eight years old, low LVR",
    "L0041070": "New loan with a large deposit",
}
N = len(SAMPLE)


# ----------------------------------------------------------------------------
# The engine's answers for the 20 loans (what the spreadsheet must reproduce)
# ----------------------------------------------------------------------------
def engine():
    if not os.path.exists(DB):
        build_database(os.path.dirname(DB))
    full, cfg = ch.default_setup(DB)
    book = full.book.set_index("loan_id").loc[list(SAMPLE)].reset_index()
    small = el.Setup.build(book, full.areas, full.anchors, full.pd_model, full.ead_model, full.lgd_model,
                           full.capital_settings)
    return full, small, cfg


def result(setup, paths) -> dict:
    r = ch.run_state_paths(setup, paths)
    f = r.loan_quarter
    return {"loss": f.el_net.sum(), "rate": f.el_net.sum() / r.starting_balance, "low": r.capital.cet1_ratio.min(),
            "q4": r.capital.cet1_ratio.iloc[4], "low_q": int(r.capital.loc[r.capital.cet1_ratio.idxmin(), "quarter"]),
            "by_loan": f.groupby("loan_id").el_net.sum().reindex(list(SAMPLE)).tolist(),
            "cet1": r.capital.cet1_ratio.tolist()}


def experiments(small, cfg):
    """(label, what to do, overrides for the workbook, engine result, what it teaches)."""
    p = {k: sc.build_paths(s, small.anchors) for k, s in cfg.presets.items()}
    sev = p["SEVERE"]
    m, lg, cs = small.pd_model, small.lgd_model, small.capital_settings

    def alt(pd_model=m, lgd_model=lg, cap=cs):
        return el.Setup.build(small.book, small.areas, small.anchors, pd_model, small.ead_model, lgd_model, cap)

    coef = {k: dict(v) for k, v in m.coefficients.items()}
    coef["unemployment_change"]["value"] = 0.30
    x2 = replace(m, coefficients=coef)
    lo, hi = 0.0, 1.0                                     # severity where CET1 touches the buffer line
    for _ in range(12):
        mid = (lo + hi) / 2
        low = result(small, sc.blend(p["BASE"], sev, mid))["low"]
        lo, hi = (mid, hi) if low > cs.buffer_floor_ratio else (lo, mid)
    dial = round((lo + hi) / 2, 2)
    profit = replace(cs, pre_provision_profit_rate_pa=0.01, tax_rate=0.30)
    ex = [
        ("E1", "Baseline", "Scenario: pick BASE.", {"scenario_pick": "BASE"}, result(small, p["BASE"]),
         "Even a calm path has some loss. The stress effect is the difference from this, not the whole number."),
        ("E2", "Rates only", "Scenario: pick RATE_200.", {"scenario_pick": "RATE_200"}, result(small, p["RATE_200"]),
         "Higher repayments raise PD, but the homes still cover most of the debt, so losses stay modest."),
        ("E3", "House prices only", "Scenario: pick HPI_30.", {"scenario_pick": "HPI_30"}, result(small, p["HPI_30"]),
         "Mostly an LGD story: not many more defaults, but each one costs more."),
        ("E4", "Half of SEVERE", "Scenario: SEVERE with severity 50%.", {"severity": 0.5},
         result(small, sc.blend(p["BASE"], sev, 0.5)),
         "Half the shock gives far less than half the loss. Losses are convex: PD and LGD multiply, and equity "
         "absorbs the first part of a price fall."),
        ("E5", "Insurer pays less", "Settings: LMI share of claim paid 50% (from 66%).", {"lgd_lmi_paid": 0.5},
         result(alt(lgd_model=replace(lg, lmi_claim_paid_share=0.5)), sev),
         "Only insured loans change. Insurance is a promise from someone hit by the same event."),
        ("E6", "Jobs matter twice as much", "Settings: unemployment coefficient 0.30 (from 0.15).",
         {"pd_unemployment": 0.30}, result(alt(pd_model=x2), sev),
         "The largest judgement in the PD model. Today's PD does not move, because today's unemployment change is 0."),
        ("E7", "Slower sales", "Settings: workout 8 quarters (from 4).", {"lgd_workout_q": 8},
         result(alt(lgd_model=replace(lg, workout_quarters=8)), sev),
         "Longer holding costs, more discounting, and early defaults now sell nearer the bottom."),
        ("E8", "Add profit and tax", "Settings: profit 1% a year, tax 30%.", {"cap_profit": 0.01, "cap_tax": 0.30},
         result(alt(cap=profit), sev),
         "The loss is identical. Earnings are the first line of defence, before capital."),
        ("E9", "Risk weights ignore the stress", "Settings: point-in-time weight 0 (from 25%).", {"cap_pit": 0.0},
         result(alt(cap=replace(cs, pit_weight=0.0)), sev),
         "Same loss, better ratio. The gap to the normal run is the part of the fall caused by risk weights rising."),
        ("E10", "Risk weights follow it fully", "Settings: point-in-time weight 100%.", {"cap_pit": 1.0},
         result(alt(cap=replace(cs, pit_weight=1.0)), sev),
         "Same loss, much worse ratio. Never quote a CET1 low point without saying which setting was used."),
        ("E11", "Reverse stress test", "On the Scenario tab with SEVERE picked, open Data > What-If Analysis > Goal Seek. "
         f"Set cell K5, to value {cs.buffer_floor_ratio}, by changing cell B5.", {"severity": dial},
         result(small, sc.blend(p["BASE"], sev, dial)),
         f"The answer is a severity near {dial:.0%}. Start from the failure and ask how bad things must be to get there."),
    ]
    return p, ex


# ----------------------------------------------------------------------------
# The workbook
# ----------------------------------------------------------------------------
class Book:
    """Thin layer over xlsxwriter: defined names, styles, and cached formula results."""

    def __init__(self, path, cache=None, overrides=None):
        self.wb = xlsxwriter.Workbook(path)
        self.cache, self.over = cache or {}, overrides or {}
        self.fmt_cache = {}

    def f(self, **kw):
        key = json.dumps(kw, sort_keys=True)
        if key not in self.fmt_cache:
            self.fmt_cache[key] = self.wb.add_format({"font_name": "Arial", "font_size": 10, "valign": "vcenter", **kw})
        return self.fmt_cache[key]

    def sheet(self, name, colour, widths):
        ws = self.wb.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.set_tab_color(colour)
        for i, w in enumerate(widths):
            ws.set_column(i, i, w, self.f())
        return ws

    def formula(self, ws, r, c, formula, fmt):
        ws.write_formula(r, c, formula, fmt, self.cache.get((ws.name, xl_rowcol_to_cell(r, c)), "" if self.cache else 0))

    def named_input(self, ws, r, c, name, value, fmt):
        ws.write(r, c, self.over.get(name, value), fmt)
        self.wb.define_name(name, f"='{ws.name}'!{xl_rowcol_to_cell(r, c, True, True)}")


PURPLE, INPUT, HEAD, SOFT, GOOD, BAD = "#6B4F8F", "#FFF8DC", "#EFEAF5", "#F7F5F0", "#DDF0E1", "#F9DDD9"
MONEY, PCT1, PCT2, PCT3, NUM2, NUM4 = "#,##0", "0.0%", "0.00%", "0.000%", "0.00", "0.0000"


def styles(b):
    return dict(
        title=b.f(bold=True, font_size=16, font_color=PURPLE), text=b.f(text_wrap=True, valign="top"),
        note=b.f(text_wrap=True, valign="top", font_color="#666666", italic=True),
        h=b.f(bold=True, font_color="#FFFFFF", bg_color=PURPLE, text_wrap=True, border=1, border_color="#FFFFFF"),
        sec=b.f(bold=True, font_color=PURPLE, bg_color=HEAD), bold=b.f(bold=True, text_wrap=True),
        inp=lambda nf="General": b.f(bg_color=INPUT, font_color="#0000FF", border=1, border_color="#D8CFA8", num_format=nf),
        out=lambda nf="General": b.f(num_format=nf), key=lambda nf="General": b.f(num_format=nf, bold=True, bg_color=SOFT),
    )


def settings_rows(full):
    c = full.pd_model.coefficients
    e, g, k = full.ead_model, full.lgd_model, full.capital_settings
    a = full.anchors.start
    return [
        ("Today's economy", None),
        ("start_cash", "Cash rate today (%)", a["cash_rate"], "0.00", "Anchor", "RBA cash rate used when the book was built."),
        ("start_unemp", "SA unemployment today (%)", a["sa_unemployment_rate"], "0.0", "Anchor", "Jobs and Skills Australia, Sep 2026."),
        ("Probability of default (PD): added to the log-odds", None),
        ("pd_intercept", "Intercept", full.pd_model.intercept, "0.0000", "Calibrated", "Solved so the full 50,000-loan book averages a 1% chance of default over 12 months today."),
        ("pd_dsr", "Per 1.00 of DSR above the threshold", c["dsr_excess"]["value"], "0.00", "Judgement", "10 points of DSR above 30% multiplies the odds by exp(0.6) = 1.8."),
        ("pd_dsr_from", "DSR threshold", c["dsr_excess"]["threshold"], "0%", "Convention", "30% of gross income is the usual 'mortgage stress' line."),
        ("pd_shock", "Per 1.00 rise in the repayment", c["payment_shock"]["value"], "0.00", "Judgement", "A jump hurts more than a level people are used to."),
        ("pd_unemployment", "Per point of unemployment, times job sensitivity", c["unemployment_change"]["value"], "0.00", "Benchmarked", "Set so SEVERE defaults land near published Australian stress tests. The biggest judgement in the model."),
        ("pd_thin", "Per 1.00 of LVR above 80%", c["lvr_over_80"]["value"], "0.00", "Judgement", "Thin equity: harder to sell or refinance out of trouble."),
        ("pd_negeq", "Per 1.00 of LVR above 100%", c["negative_equity"]["value"], "0.00", "Judgement", "Kept moderate: Australian loans are full recourse."),
        ("pd_double", "Double trigger (negative equity AND strain)", c["double_trigger"]["value"], "0.00", "Judgement", "Cannot pay and cannot sell to clear the debt. Odds x1.4."),
        ("pd_double_dsr", "Double trigger: strain if DSR above", c["double_trigger"]["dsr_threshold"], "0%", "Judgement", "Either this or the next line counts as strain."),
        ("pd_double_unemp", "Double trigger: strain if job shock above", c["double_trigger"]["unemployment_threshold"], "0.0", "Judgement", "Unemployment change x job sensitivity, in points."),
        ("pd_buffer", "Per ln(1 + months of savings)", c["buffer"]["value"], "0.00", "Judgement", "12 months of repayments saved multiplies the odds by 0.46."),
        ("pd_score", "Per 100 credit score points above 780", c["credit_score"]["value"], "0.00", "Judgement", "Repayment behaviour the economy does not explain."),
        ("pd_parttime", "Part-time employee", c["employment"]["values"]["PAYG part-time"], "0.00", "Judgement", "Income swings. Full-time is 0."),
        ("pd_selfemp", "Self-employed", c["employment"]["values"]["Self-employed"], "0.00", "Judgement", ""),
        ("pd_casual", "Casual or contract", c["employment"]["values"]["Casual/contract"], "0.00", "Judgement", ""),
        ("pd_arr30", "30 days behind today", c["arrears_at_start"]["values"]["30"], "0.00", "Judgement", "Already late loans are far more likely to reach 90 days."),
        ("pd_arr60", "60 days behind today", c["arrears_at_start"]["values"]["60"], "0.00", "Judgement", ""),
        ("pd_arr_fade", "Arrears effect kept each quarter", c["arrears_at_start"]["decay_per_quarter"], "0%", "Judgement", "Most early arrears cure or default within a few quarters."),
        ("pd_hardship", "In a hardship arrangement", c["hardship"]["value"], "0.00", "Judgement", ""),
        ("pd_hard_fade", "Hardship effect kept each quarter", c["hardship"]["decay_per_quarter"], "0%", "Judgement", ""),
        ("pd_fhb", "First home buyer in first 3 years", c["recent_first_home_buyer"]["value"], "0.00", "Judgement", "Small on purpose: most of their risk is already in LVR and DSR."),
        ("Exposure at default (EAD)", None),
        ("ead_months", "Months of missed interest added", e.months_of_arrears_capitalised, "0", "Definition", "Default means 90 or more days late, so about three missed repayments."),
        ("ead_ccf", "Share of unused redraw that gets drawn", e.redraw_ccf, "0%", "Judgement", "Credit conversion factor (CCF). People in trouble use available money first."),
        ("Loss given default (LGD)", None),
        ("lgd_workout_q", "Quarters from default to sale", g.workout_quarters, "0", "Judgement", "Notices, possession, marketing and settlement: about a year."),
        ("lgd_disc_house", "Forced-sale discount: house", g.forced_sale_discount["House"], "0%", "Judgement", "Rushed sale, often a run-down home."),
        ("lgd_disc_town", "Forced-sale discount: townhouse", g.forced_sale_discount["Townhouse"], "0%", "Judgement", ""),
        ("lgd_disc_unit", "Forced-sale discount: unit", g.forced_sale_discount["Unit/Apartment"], "0%", "Judgement", "Fewer buyers."),
        ("lgd_sale_cost", "Sale costs (share of price)", g.sale_costs_share_of_price, "0%", "Judgement", "Agent, legal and advertising."),
        ("lgd_hold_cost", "Holding costs (share of value, per year)", g.holding_costs_share_of_value_per_year, "0%", "Judgement", "Rates, insurance, repairs, enforcement."),
        ("lgd_sale_int", "Chance of sale: intercept", g.possession["intercept"], "0.00", "Judgement", "Gives a 30% chance of a forced sale at 80% LVR."),
        ("lgd_sale_slope", "Chance of sale: LVR slope", g.possession["lvr_slope"], "0.0", "Judgement", "59% at 100% LVR. With equity, people sell for themselves."),
        ("lgd_sale_pivot", "Chance of sale: LVR pivot", g.possession["lvr_pivot"], "0%", "Judgement", ""),
        ("lgd_cure_loss", "Loss when the loan is not force-sold", g.cure_loss_rate, "0.0%", "Judgement", "Collection costs and late interest."),
        ("lgd_lmi_paid", "LMI: share of the shortfall paid", g.lmi_claim_paid_share, "0%", "Benchmarked", "Recovery rate the RBA uses for insured loans (RDP 2022-03)."),
        ("lgd_hgs_cap", "Home Guarantee: most covered (share of value)", g.home_guarantee_max_share_of_value, "0%", "Scheme rule", "The government covers the part of the loan above 80% LVR, up to 15%."),
        ("Capital (simplified APRA APS 113 mortgage formula)", None),
        ("cap_corr", "Asset correlation (R)", k.asset_correlation, "0.00", "Regulatory", "How far borrowers get into trouble together."),
        ("cap_conf", "Confidence level", k.confidence, "0.0%", "Regulatory", "Cover all but the worst 1 year in 1,000."),
        ("cap_mult_oo", "Multiplier: owner-occupier paying principal", k.rw_multiplier["owner_occupier_pi"], "0.0", "Regulatory", "APRA's add-on to the Basel formula."),
        ("cap_mult_other", "Multiplier: investor or interest-only", k.rw_multiplier["other"], "0.0", "Regulatory", ""),
        ("cap_scale", "Scaling factor on all RWA", k.scaling_factor, "0.0", "Regulatory", ""),
        ("cap_rw_floor", "Lowest risk weight", k.rw_floor, "0%", "Regulatory", ""),
        ("cap_pd_floor", "Lowest PD", k.pd_floor, "0.00%", "Regulatory", ""),
        ("cap_lgd_floor", "Lowest LGD", k.lgd_floor, "0%", "Regulatory", "Stops good years making mortgages look free of risk."),
        ("cap_lmi_cut", "LGD cut for insured loans above 80% LVR", k.lmi_lgd_reduction, "0%", "Regulatory", "All the credit capital gives for LMI."),
        ("cap_pit", "Point-in-time weight", k.pit_weight, "0%", "Judgement", "How far risk weights follow the scenario. The capital result is very sensitive to it."),
        ("cap_start", "Starting CET1 ratio", k.starting_cet1_ratio, "0.0%", "Judgement", "In the range large Australian banks report."),
        ("cap_buffer", "Buffer line", k.buffer_floor_ratio, "0.00%", "Regulatory", "4.5% + 3.75% + 1.0%. Below it, dividends and bonuses are restricted."),
        ("cap_min", "Minimum", k.minimum_ratio, "0.0%", "Regulatory", "4.5% of RWA."),
        ("cap_profit", "Profit before losses (share of balance, per year)", k.pre_provision_profit_rate_pa, "0.0%", "Choice", "0 shows the credit loss alone. The dashboard uses 1%."),
        ("cap_tax", "Tax on profit after losses", k.tax_rate, "0%", "Choice", "The dashboard uses 30%."),
    ]


LOAN_COLS = [  # key, header, format, source column
    ("id", "Loan", "@", "loan_id"), ("story", "Who", "@", None), ("purpose", "Purpose", "@", "loan_purpose"),
    ("bal", "Balance $", MONEY, "current_balance"), ("value", "Property value $", MONEY, "current_indexed_valuation"),
    ("rate", "Rate %", NUM2, "interest_rate"), ("ratetype", "Rate type", "@", "rate_type"),
    ("fixend", "Fixed until", "mmm yyyy", "fixed_expiry_date"), ("revert", "Rate after fixed %", NUM2, "revert_variable_rate"),
    ("reptype", "Repayment type", "@", "repayment_type"), ("ioend", "Interest-only until", "mmm yyyy", "io_expiry_date"),
    ("term", "Months left", "0", "remaining_term_months"), ("pmt", "Repayment today $/month", MONEY, "scheduled_monthly_repayment"),
    ("income", "Gross income $/year", MONEY, "gross_income_current"), ("offset", "Offset $", MONEY, "offset_balance"),
    ("redraw", "Redraw available $", MONEY, "redraw_available"), ("savings", "Savings $", MONEY, "liquid_savings"),
    ("score", "Credit score", "0", "credit_score"), ("job", "Employment", "@", "employment_type"),
    ("jobsens", "Job sensitivity", NUM2, "unemployment_sensitivity"), ("arrears", "Days behind", "0", "arrears_bucket"),
    ("hardship", "Hardship (1 = yes)", "0", "hardship_flag"), ("fhb", "First home buyer (1 = yes)", "0", "first_home_buyer"),
    ("age", "Loan age, months", "0", "seasoning_months"), ("dwelling", "Dwelling", "@", "dwelling_type"),
    ("lmi", "LMI (1 = yes)", "0", "lmi_insured"), ("hgs", "Home Guarantee (1 = yes)", "0", "home_guarantee_scheme"),
    ("lvr0", "LVR when written", PCT1, "lvr_at_origination"), ("value0", "Value when written $", MONEY, "valuation_at_origination"),
    ("sa2", "Suburb area (SA2)", "@", "sa2_name"), ("u_now", "Local unemployment %", NUM2, None),
    ("beta", "Price sensitivity (beta)", "0.000", None),
]

# The engine's loan-quarter table. {x} = this row's column x; {^x} = the row above; [x] = the loan's fact x.
CALC = [
    ("WHO AND WHEN", [
        ("loan", "Loan", "", None, "@"), ("q", "Quarter", "0 = today", None, "0"),
        ("n", "Loan row", "Position on the Loans tab", f"=MATCH({{loan}},Loans!$A$6:$A${5 + N},0)", "0"),
        ("mid", "Month number", "Middle month of the quarter, to compare with expiry dates", "=2027*12+3*(MAX({q},1)-1)+1", "0"),
    ]),
    ("SCENARIO, LOCAL", [
        ("dcash", "Cash rate change (points)", "From the Scenario tab", "=INDEX(path_cash,{q}+1)-start_cash", NUM2),
        ("dprice", "Local price change", "State change x suburb beta", "=ROUND(INDEX(path_price,{q}+1)*[beta],4)", PCT2),
        ("du", "Local unemployment change (points)", "State path plus the suburb's own gap, which widens in a stress",
         "=ROUND(INDEX(path_unemp,{q}+1)+([u_now]-start_unemp)*INDEX(path_unemp,{q}+1)/start_unemp,2)-[u_now]", NUM2),
    ]),
    ("THE LOAN THIS QUARTER", [
        ("bal", "Balance at start $", "Last quarter's balance after three repayments",
         "=IF({q}<=1,[bal],IF({^io}=1,{^bal},MAX({^bal}*(1+{^rate}/1200)^3-{^pmt}*((1+{^rate}/1200)^3-1)/({^rate}/1200),0)))", MONEY),
        ("fix", "Still fixed?", "1 until the fixed period ends", '=IF(AND([ratetype]="Fixed",YEAR([fixend])*12+MONTH([fixend])-1>{mid}),1,0)', "0"),
        ("io", "Interest-only?", "1 until the interest-only period ends", '=IF(AND([reptype]="Interest-only",YEAR([ioend])*12+MONTH([ioend])-1>{mid}),1,0)', "0"),
        ("rate", "Loan rate %", "Moves with the cash rate, unless fixed", '=IF({fix}=1,[rate],MAX(IF([ratetype]="Fixed",[revert],[rate])+{dcash},0.5))', NUM2),
        ("pmt", "Repayment $/month", "Interest only, or the usual loan formula over the months left",
         "=IF({io}=1,{bal}*{rate}/1200,PMT({rate}/1200,MAX([term]-3*(MAX({q},1)-1),12),-{bal}))", MONEY),
        ("dsr", "DSR", "Yearly repayments / gross income", "={pmt}*12/[income]", PCT1),
        ("shock", "Repayment rise", "Against today's repayment", "={pmt}/[pmt]-1", PCT1),
        ("value", "Property value $", "Today's value x (1 + local price change)", "=[value]*(1+{dprice})", MONEY),
        ("lvr", "LVR", "Balance / value", "={bal}/{value}", PCT1),
        ("job", "Job shock", "Local unemployment change x job sensitivity", "={du}*[jobsens]", NUM2),
        ("months", "Months of savings", "(Offset + redraw + savings) / repayment", "=([offset]+[redraw]+[savings])/{pmt}", "0.0"),
    ]),
    ("PD: ADD UP THE LOG-ODDS", [
        ("z_dsr", "Serviceability", "", "=pd_dsr*MAX({dsr}-pd_dsr_from,0)", "0.000"),
        ("z_shock", "Repayment rise", "", "=pd_shock*MAX({shock},0)", "0.000"),
        ("z_job", "Job loss", "", "=pd_unemployment*{job}", "0.000"),
        ("z_thin", "Thin equity", "", "=pd_thin*MAX({lvr}-0.8,0)", "0.000"),
        ("z_neg", "Negative equity", "", "=pd_negeq*MAX({lvr}-1,0)", "0.000"),
        ("z_double", "Double trigger", "Negative equity AND (high DSR OR job shock)", "=IF(AND({lvr}>1,OR({dsr}>pd_double_dsr,{job}>pd_double_unemp)),pd_double,0)", "0.000"),
        ("z_save", "Savings", "", "=pd_buffer*LN(1+{months})", "0.000"),
        ("z_fixed", "Borrower facts", "Score, job type, arrears, hardship, new first home buyer",
         '=pd_score*([score]-780)/100+IF([job]="PAYG part-time",pd_parttime,IF([job]="Self-employed",pd_selfemp,IF([job]="Casual/contract",pd_casual,0)))'
         "+IF([arrears]=30,pd_arr30,IF([arrears]=60,pd_arr60,0))*pd_arr_fade^(MAX({q},1)-1)+pd_hardship*[hardship]*pd_hard_fade^(MAX({q},1)-1)"
         "+IF(AND([fhb]=1,[age]<=36),pd_fhb,0)", "0.000"),
        ("z", "Total log-odds", "Intercept plus all the terms", "=pd_intercept+SUM({z_dsr}:{z_fixed})", "0.000"),
        ("pd", "PD this quarter", "1 / (1 + exp(-log-odds)), if still performing", "=1/(1+EXP(-{z}))", PCT3),
        ("alive", "Still performing at start", "Last quarter's figure x (1 - last quarter's PD)", "=IF({q}<=1,1,{^alive}*(1-{^pd}))", PCT2),
        ("def", "Chance of default in this quarter", "Still performing x PD", "=IF({q}=0,0,{alive}*{pd})", PCT3),
    ]),
    ("EAD", [
        ("ead", "EAD $", "Balance + missed interest + redraw drawn", "={bal}+{bal}*{rate}/1200*ead_months+ead_ccf*[redraw]", MONEY),
    ]),
    ("LGD: THE SALE WATERFALL", [
        ("vsale", "Value when sold $", "Value one workout later (last known value after quarter 12)",
         "=IF({q}=0,{value},INDEX({value:all},ROW()-5+MIN(lgd_workout_q,12-{q})))", MONEY),
        ("net", "Net proceeds $", "After the forced-sale discount, sale costs and holding costs",
         '={vsale}*(1-IF([dwelling]="House",lgd_disc_house,IF([dwelling]="Townhouse",lgd_disc_town,lgd_disc_unit)))*(1-lgd_sale_cost)-{vsale}*lgd_hold_cost*lgd_workout_q/4', MONEY),
        ("pv", "Recovery today $", "Discounted back to the default date at the loan rate", "=MAX({net},0)/(1+{rate}/100)^(lgd_workout_q/4)", MONEY),
        ("short", "Shortfall $", "EAD less recovery, never below 0", "=MAX({ead}-{pv},0)", MONEY),
        ("psale", "Chance of forced sale", "Rises with EAD / value at default", "=1/(1+EXP(-(lgd_sale_int+lgd_sale_slope*({ead}/{value}-lgd_sale_pivot))))", PCT1),
        ("lmi", "LMI pays $", "Insured loans only", "=[lmi]*lgd_lmi_paid*{short}", MONEY),
        ("hgs", "Guarantee pays $", "Scheme loans only", "=[hgs]*MIN({short},MIN(MAX([lvr0]-0.8,0),lgd_hgs_cap)*[value0])", MONEY),
        ("lgdg", "LGD before insurance", "Chance of sale x shortfall share + chance of cure x 1%", "={psale}*{short}/{ead}+(1-{psale})*lgd_cure_loss", PCT2),
        ("lgdn", "LGD after insurance", "Same, with the shortfall reduced by what insurers pay", "={psale}*({short}-{lmi}-{hgs})/{ead}+(1-{psale})*lgd_cure_loss", PCT2),
    ]),
    ("EXPECTED LOSS", [
        ("elg", "Loss before insurance $", "Default chance x EAD x LGD", "={def}*{ead}*{lgdg}", "#,##0.00"),
        ("eln", "Expected loss $", "Default chance x EAD x LGD after insurance", "={def}*{ead}*{lgdn}", "#,##0.00"),
    ]),
    ("CAPITAL", [
        ("pdc", "Capital PD (yearly)", "Part scenario, part today's, never below the floor",
         "=MIN(MAX(IF({q}=0,0,cap_pit)*(1-(1-{pd})^4)+(1-IF({q}=0,0,cap_pit))*(1-(1-INDEX({pd:all},ROW()-5-{q}))^4),cap_pd_floor),0.9999)", PCT2),
        ("lgdc", "Capital LGD", "Same blend, before insurance; 20% cut if insured above 80% LVR; floor",
         "=MAX((cap_pit*{lgdg}+(1-cap_pit)*INDEX({lgdg:all},ROW()-5-{q}))*IF(AND([lmi]=1,[lvr0]>0.8),1-cap_lmi_cut,1),cap_lgd_floor)", PCT2),
        ("k", "K", "Loss in a 1-in-1,000 year, less the loss already expected",
         "={lgdc}*(NORMSDIST((NORMSINV({pdc})+SQRT(cap_corr)*NORMSINV(cap_conf))/SQRT(1-cap_corr))-{pdc})", PCT2),
        ("rw", "Risk weight", "K x 12.5 x APRA multiplier",
         '=MAX({k}*12.5*IF(AND([purpose]="Owner-occupier",[reptype]="Principal and interest"),cap_mult_oo,cap_mult_other),cap_rw_floor)', PCT1),
        ("rwa", "RWA $", "Still performing x (balance + 75% of redraw) x risk weight x 1.1", "={alive}*({bal}+ead_ccf*[redraw])*{rw}*cap_scale", MONEY),
    ]),
]


def build(path, full, small, cfg, presets_paths, ex, cache=None, overrides=None):
    import re
    b = Book(path, cache, overrides)
    S = styles(b)
    wb = b.wb

    def heading(ws, title, sub, width):
        ws.set_row(0, 26)
        ws.write(0, 0, title, S["title"])
        ws.merge_range(1, 0, 1, width, sub, S["text"])

    # create in tab order
    start = b.sheet("Start here", PURPLE, [20, 95])
    practice = b.sheet("Practice", "#D9A441", [7, 46, 18, 16, 74])
    one = b.sheet("One loan", "#3E8E6E", [26, 18, 70, 3, 9, 10, 10, 10, 12])
    res = b.sheet("Results", "#3E8E6E", [34, 21, 15, 15, 15, 15, 15, 15, 15, 15])
    scn = b.sheet("Scenario", "#C75D4D", [16, 26, 12, 12, 14, 13, 13, 12, 12, 14, 14, 12, 14])
    stg = b.sheet("Settings", "#C75D4D", [50, 13, 14, 80])
    loans = b.sheet("Loans", "#5B7DB1", [11, 46] + [14] * 30)
    calc = b.sheet("Calc", "#5B7DB1", [])
    chk = b.sheet("Engine check", "#888888", [12, 46, 16, 16, 14, 12, 3, 22, 16, 16, 14])
    ans = b.sheet("Answers", "#888888", [7, 46, 18, 100])

    # ---------------- Settings
    heading(stg, "Settings", "Every number the models use, with where it came from. Yellow cells with blue text are inputs: "
            "change one and watch the Results tab. Press Ctrl+Z to undo. 'Judgement' means chosen by hand and open to challenge.", 3)
    stg.set_row(1, 32)
    for j, t in enumerate(["Setting", "Value", "Kind", "Why"]):
        stg.write(3, j, t, S["h"])
    r = 4
    for row in settings_rows(full):
        if row[1] is None:
            stg.merge_range(r, 0, r, 3, row[0], S["sec"])
        else:
            name, label, val, nf, kind, why = row
            stg.write(r, 0, label, S["out"]())
            b.named_input(stg, r, 1, name, val, S["inp"](nf))
            stg.write(r, 2, kind, S["out"]())
            stg.write(r, 3, why, S["text"])
        r += 1
    stg.freeze_panes(4, 1)

    # ---------------- Scenario
    heading(scn, "Scenario", "A scenario is a story turned into three quarterly paths. Pick one below, or type your own numbers in the MINE row.", 12)
    scn.set_row(1, 18)
    ids = list(cfg.presets) + ["MINE"]
    scn.write("A4", "Scenario", S["bold"])
    b.named_input(scn, 3, 1, "scenario_pick", "SEVERE", S["inp"]("@"))
    scn.data_validation("B4", {"validate": "list", "source": ids})
    scn.write("C4", "Pick from the list", b.f(font_color="#666666", italic=True))
    for x, lab, src, nf in ((4, "Loss rate, 3 years, now", "=Results!B11", PCT2), (5, "Lowest CET1 ratio, now", "=Results!B15", PCT2)):
        scn.write(f"I{x}", lab, b.f(bold=True))
        b.formula(scn, x - 1, 10, src, S["key"](nf))
    scn.write("A5", "Severity", S["bold"])
    b.named_input(scn, 4, 1, "severity", 1.0, S["inp"]("0%"))
    scn.merge_range("C5:H5", "100% = the scenario as written. 50% = halfway from Baseline to it. 0% = Baseline.", S["note"])
    heads = ["Scenario", "Name", "Cash: peak change (bp)", "Cash: quarter of peak", "Cash: later level (bp), optional", "Cash: quarter reached",
             "Cash: recovery per quarter", "Prices: peak change", "Prices: quarter of peak", "Prices: recovery per quarter",
             "Jobs: peak rate %", "Jobs: quarter of peak", "Jobs: recovery per quarter"]
    scn.set_row(6, 42)
    for j, t in enumerate(heads):
        scn.write(6, j, t, S["h"])
    nfs = ["@", "@", "0", "0", "0", "0", "0%", "0%", "0", "0%", "0.0", "0", "0%"]
    for i, sid in enumerate(ids):
        s = cfg.presets.get(sid, cfg.presets["UNEMP_8"])
        c, p, u = (s.paths[v] for v in ("cash_rate", "sa_hpi_change_from_now", "sa_unemployment_rate"))
        k2 = c.keypoints[-1] if c.keypoints else (None, None)
        vals = [sid, s.name if sid != "MINE" else "Type your own here", c.peak, c.quarters_to_peak, k2[1], k2[0], c.recovery_per_quarter,
                p.peak, p.quarters_to_peak, p.recovery_per_quarter, u.peak, u.quarters_to_peak, u.recovery_per_quarter]
        for j, v in enumerate(vals):
            f = S["inp"](nfs[j]) if j > 1 else S["out"]()
            scn.write_blank(7 + i, j, None, f) if v is None else scn.write(7 + i, j, v, f)
    last = 7 + len(ids)                       # excel row number of the last scenario
    t0 = last + 3                             # excel row of the path header
    scn.write(t0 - 2, 0, "Paths used by the Calc tab", S["sec"])
    for j, t in enumerate(["Quarter", "Period", "Cash rate %", "House prices, change from today", "SA unemployment %", "", "Cash change (bp), picked",
                           "Prices, picked", "Unemployment, picked", "", "Cash change (bp), Baseline", "Prices, Baseline", "Unemployment, Baseline"]):
        if t:
            scn.write(t0 - 1, j, t, S["h"])
    scn.set_row(t0 - 1, 42)

    def param(col, who):
        return f"INDEX(${col}$8:${col}${last},MATCH({who},$A$8:$A${last},0))"

    labels = ["Today"] + [f"{['Mar', 'Jun', 'Sep', 'Dec'][(q - 1) % 4]} {2027 + (q - 1) // 4}" for q in range(1, H + 1)]
    for q in range(H + 1):
        rr = t0 + q                            # zero-based row; excel row rr+1
        x = rr + 1
        scn.write(rr, 0, q, S["out"]("0"))
        scn.write(rr, 1, labels[q], S["out"]())
        for (cc, cp, cu), who in [(("G", "H", "I"), "scenario_pick"), (("K", "L", "M"), '"BASE"')]:
            pk, n, p2, n2, rec = (param(z, who) for z in "CDEFG")
            cash = (f"=IF($A{x}<={n},{pk}*$A{x}/{n},IF({n2}=0,{pk}*MAX(1-{rec}*($A{x}-{n}),0),"
                    f"IF($A{x}>={n2},{p2},{pk}+({p2}-{pk})*($A{x}-{n})/({n2}-{n}))))")
            ramp = lambda pk, n, rec: f"{pk}*MIN($A{x}/{n},1)*MAX(1-{rec}*MAX($A{x}-{n},0),0)"  # noqa: E731
            col = lambda z: ord(z) - 65  # noqa: E731
            b.formula(scn, rr, col(cc), cash, S["out"]("0"))
            b.formula(scn, rr, col(cp), "=ROUND(" + ramp(param("H", who), param("I", who), param("J", who)) + ",4)", S["out"](PCT2))
            b.formula(scn, rr, col(cu), "=ROUND(start_unemp+" + ramp(f"({param('K', who)}-start_unemp)", param("L", who), param("M", who)) + ",2)", S["out"](NUM2))
        b.formula(scn, rr, 2, f"=MAX(ROUND(start_cash+(K{x}+severity*(G{x}-K{x}))/100,2),0.1)", S["key"](NUM2))
        b.formula(scn, rr, 3, f"=ROUND(L{x}+severity*(H{x}-L{x}),4)", S["key"](PCT2))
        b.formula(scn, rr, 4, f"=ROUND(M{x}+severity*(I{x}-M{x}),2)", S["key"](NUM2))
    a, z = t0 + 1, t0 + 1 + H
    for nm, c in [("path_cash", "C"), ("path_price", "D"), ("path_unemp", "E")]:
        wb.define_name(nm, f"=Scenario!${c}${a}:${c}${z}")
    ch1 = wb.add_chart({"type": "line"})
    for c, nm, colr, y2 in [("C", "Cash rate %", "#5B7DB1", 0), ("E", "Unemployment %", "#C75D4D", 0), ("D", "House prices (right)", "#6B4F8F", 1)]:
        ch1.add_series({"name": nm, "categories": f"=Scenario!$B${a}:$B${z}", "values": f"=Scenario!${c}${a}:${c}${z}",
                        "line": {"color": colr, "width": 2.25}, "y2_axis": y2})
    ch1.set_title({"name": "The three paths", "name_font": {"size": 12}})
    ch1.set_y_axis({"name": "%", "major_gridlines": {"visible": True, "line": {"color": "#E5E5E5"}}})
    ch1.set_y2_axis({"name": "Change from today", "num_format": "0%"})
    ch1.set_x_axis({"label_position": "low"})
    ch1.set_legend({"position": "bottom"})
    ch1.set_size({"width": 760, "height": 300})
    scn.insert_chart(z + 1, 0, ch1)

    # ---------------- Loans
    heading(loans, "The 20 sample loans", "Real rows from the project's made-up loan book, picked to show different risks. They are not "
            "a fair sample of the 50,000 loans, so their totals are not the project's headline results.", 9)
    loans.set_row(1, 32)
    loans.set_row(4, 42)
    sb = small.book.merge(small.areas[["sa2_code", "unemployment_rate_now", "hpi_beta"]], on="sa2_code", how="left").set_index("loan_id").loc[list(SAMPLE)].reset_index()
    lcol = {}
    for j, (k, head, nf, src) in enumerate(LOAN_COLS):
        lcol[k] = xl_col_to_name(j)
        loans.write(4, j, head, S["h"])
        for i, row in sb.iterrows():
            v = {"story": SAMPLE[row.loan_id], "u_now": row.unemployment_rate_now, "beta": row.hpi_beta}.get(k) if src is None else row[src]
            f = S["out"](nf) if k in ("id", "story", "sa2") else S["inp"](nf)
            if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NaT or pd.isna(v):
                loans.write_blank(5 + i, j, None, f)
            elif k in ("fixend", "ioend"):
                loans.write_datetime(5 + i, j, pd.Timestamp(v).to_pydatetime(), f)
            else:
                loans.write(5 + i, j, v.item() if hasattr(v, "item") else v, f)
    loans.freeze_panes(5, 2)

    # ---------------- Calc
    calc.set_row(0, 26)
    calc.write(0, 0, "Calc: one row per loan per quarter", S["title"])
    calc.write(1, 0, "This is the engine's working table. Every stage adds columns to the right. Row 4 says each formula in words. Nothing to type here.", b.f())
    cols = [(g, *c) for g, cs in CALC for c in cs]
    ccol = {c[1]: xl_col_to_name(j) for j, c in enumerate(cols)}
    first, lastr = 6, 5 + N * (H + 1)
    calc.set_row(3, 78)
    calc.set_row(4, 42)
    j = 0
    for n, (g, cs) in enumerate(CALC):
        f = b.f(bold=True, bg_color=["#E3DCEE", "#F3E3C9"][n % 2], font_color="#333333")
        for i in range(len(cs)):
            calc.write(2, j + i, g if i == 0 else "", f)
        j += len(cs)
    for j, (_, k, head, words, _, _) in enumerate(cols):
        calc.write(3, j, words, b.f(text_wrap=True, valign="top", font_size=8, font_color="#666666"))
        calc.write(4, j, head, S["h"])
        calc.set_column(j, j, 13)

    def expand(tpl, x):
        t = re.sub(r"\[(\w+)\]", lambda m: f"INDEX(Loans!${lcol[m[1]]}$6:${lcol[m[1]]}${5 + N},${ccol['n']}{x})", tpl)
        t = re.sub(r"\{\^(\w+)\}", lambda m: f"{ccol[m[1]]}{x - 1}", t)
        t = re.sub(r"\{(\w+):all\}", lambda m: f"${ccol[m[1]]}${first}:${ccol[m[1]]}${lastr}", t)
        return re.sub(r"\{(\w+)\}", lambda m: f"{ccol[m[1]]}{x}", t)

    x = first
    for lid in SAMPLE:
        for q in range(H + 1):
            for j, (_, k, _, _, tpl, nf) in enumerate(cols):
                f = b.f(num_format=nf, top=1 if q == 0 else 0, top_color="#BBBBBB", **({"bg_color": SOFT} if q == 0 else {}))
                if k == "loan":
                    calc.write(x - 1, j, lid, f)
                elif k == "q":
                    calc.write(x - 1, j, q, f)
                else:
                    b.formula(calc, x - 1, j, expand(tpl, x), f)
            x += 1
    calc.freeze_panes(5, 2)
    C = lambda k: f"Calc!${ccol[k]}${first}:${ccol[k]}${lastr}"  # noqa: E731

    # ---------------- Results
    heading(res, "Results", "The 20 loans together, for the scenario picked on the Scenario tab. Use these to learn the chain. "
            "For the project's headline numbers, see the table at the bottom.", 8)
    res.set_row(1, 32)
    res.write("A4", "Scenario", S["bold"])
    b.formula(res, 3, 1, "=scenario_pick", S["key"]())
    b.formula(res, 3, 2, '=IF(severity=1,"","at "&TEXT(severity,"0%")&" severity")', S["out"]())
    qa, qz = 22, 22 + H                         # excel rows of the quarter table (quarter 0..12)
    rng = lambda c, a=qa + 1: f"{c}{a}:{c}{qz}"  # noqa: E731
    items = [
        ("Starting balance $", f"=SUMIFS({C('bal')},{C('q')},0)", MONEY, "Sum of the balances today"),
        ("Loans expected to default", f"=SUM({rng('B')})", NUM2, "Sum of the chance of default, over loans and quarters"),
        ("Average chance of default, 3 years", f"=B7/{N}", PCT2, f"Divided by {N} loans"),
        ("Expected loss before insurance $", f"=SUM({rng('D')})", MONEY, "What is lost before LMI and the guarantee pay"),
        ("Expected loss $", f"=SUM({rng('E')})", MONEY, "Sum of default chance x EAD x LGD"),
        ("Loss rate, 3 years", "=B10/B6", PCT2, "Expected loss / starting balance"),
        ("Average LGD of the loans that default", f"=B10/SUM({rng('C')})", PCT2, "Weighted by who defaults, so risky loans count more"),
        ("Share of loss paid by insurers", "=1-B10/B9", PCT1, "LMI and the Home Guarantee Scheme"),
        ("Highest rise in RWA", f"=MAX({rng('F')})/F{qa}-1", PCT1, "Borrowers look riskier, so the bank needs more capital"),
        ("Lowest CET1 ratio", f"=MIN({rng('K', qa)})", PCT2, "The number a board asks for first"),
        ("Quarter of the low", f"=MATCH(B15,{rng('K', qa)},0)-1", "0", ""),
        ("Above the buffer line?", '=IF(B15>=cap_buffer,"Yes",IF(B15>=cap_min,"No: in the buffer","No: below the minimum"))', "@", "Buffer line 9.25%, minimum 4.5%"),
        ("Average 12-month PD today", f"=1-SUMPRODUCT(({C('q')}=0)*(1-{C('pd')})^4)/{N}", PCT2, "The full book is set to 1.00%. These were picked to be riskier"),
    ]
    for i, (lab, fm, nf, why) in enumerate(items):
        res.write(5 + i, 0, lab, S["bold"])
        b.formula(res, 5 + i, 1, fm, S["key"](nf))
        res.write(5 + i, 2, why, b.f(font_color="#666666", indent=1))
    for j, t in enumerate(["Quarter", "Defaults expected", "EAD of defaults $", "Loss before insurance $", "Expected loss $", "RWA $",
                           "Profit before losses $", "Tax $", "Tax loss carried $", "CET1 capital $", "CET1 ratio"]):
        res.write(qa - 2, j, t, S["h"])
    res.set_column(10, 10, 13, b.f())
    res.set_row(qa - 2, 32)
    for q in range(H + 1):
        x = qa + q
        res.write(x - 1, 0, q, b.f(num_format="0", align="left"))
        s = lambda k: f"SUMIFS({C(k)},{C('q')},$A{x})"  # noqa: E731
        b.formula(res, x - 1, 1, "=" + s("def"), S["out"](NUM4))
        b.formula(res, x - 1, 2, f"=SUMPRODUCT(({C('q')}=$A{x})*{C('def')}*{C('ead')})", S["out"](MONEY))
        b.formula(res, x - 1, 3, "=" + s("elg"), S["out"](MONEY))
        b.formula(res, x - 1, 4, "=" + s("eln"), S["out"](MONEY))
        b.formula(res, x - 1, 5, "=" + s("rwa"), S["out"](MONEY))
        if q == 0:
            for j in (6, 7, 8):
                res.write(x - 1, j, 0, S["out"](MONEY))
            b.formula(res, x - 1, 9, f"=cap_start*F{x}", S["out"](MONEY))
        else:
            b.formula(res, x - 1, 6, f"=SUMPRODUCT(({C('q')}=$A{x})*{C('alive')}*{C('bal')})*cap_profit/4", S["out"](MONEY))
            b.formula(res, x - 1, 7, f"=cap_tax*MAX(G{x}-E{x}-I{x - 1},0)", S["out"](MONEY))
            b.formula(res, x - 1, 8, f"=MAX(-(G{x}-E{x}-I{x - 1}),0)", S["out"](MONEY))
            b.formula(res, x - 1, 9, f"=J{x - 1}+G{x}-E{x}-H{x}", S["out"](MONEY))
        b.formula(res, x - 1, 10, f"=J{x}/F{x}", S["key"](PCT2))
        for j, nm in ((11, "=cap_buffer"), (12, "=cap_min")):
            b.formula(res, x - 1, j, nm, b.f(num_format=PCT2, font_color="#999999"))
    res.write(qa - 2, 11, "Buffer line", S["h"])
    res.write(qa - 2, 12, "Minimum", S["h"])
    for col, (typ, title) in enumerate([("line", "CET1 ratio by quarter"), ("column", "Expected loss by quarter, $")]):
        c = wb.add_chart({"type": typ})
        ser = [("K", "CET1 ratio", PURPLE), ("L", "Buffer line", "#D9A441"), ("M", "Minimum", "#C75D4D")] if col == 0 else [("E", "Expected loss", "#C75D4D")]
        for k, nm, colr in ser:
            o = {"name": nm, "categories": f"=Results!$A${qa}:$A${qz}", "values": f"=Results!${k}${qa}:${k}${qz}"}
            o["line" if typ == "line" else "fill"] = {"color": colr, **({"width": 2.25} if typ == "line" else {})}
            c.add_series(o)
        c.set_title({"name": title, "name_font": {"size": 12}})
        c.set_x_axis({"name": "Quarter"})
        c.set_y_axis({"num_format": "0%" if col == 0 else "#,##0", "major_gridlines": {"visible": True, "line": {"color": "#E5E5E5"}}})
        c.set_legend({"position": "bottom"} if col == 0 else {"none": True})
        c.set_size({"width": 560, "height": 280})
        res.insert_chart(qz + 1, 0 if col == 0 else 4, c, {"x_offset": 0 if col == 0 else 40})
    fr = qz + 17
    res.write(fr, 0, "The real project: 50,000 loans, 12 quarters, no profit (from the Python engine, not live)", S["sec"])
    for j in range(1, 9):
        res.write_blank(fr, j, None, S["sec"])
    for j, t in enumerate(["Scenario", "Expected loss $m", "Loss rate", "Defaults, 3 years", "Average LGD", "Paid by insurers", "Highest rise in RWA", "Lowest CET1", "Quarter of low"]):
        res.write(fr + 1, j, t, S["h"])
    res.set_row(fr + 1, 32)
    for i, (sid, h) in enumerate(FULL.items()):
        for j, (v, nf) in enumerate(zip(h, ["@", "0.0", PCT2, PCT1, PCT1, PCT1, PCT1, PCT2, "0"])):
            res.write(fr + 2 + i, j, v, S["out"](nf) if j else S["bold"])

    # ---------------- One loan
    heading(one, "One loan, step by step", "Pick a loan and a quarter. Read down: this is the whole project for one borrower.", 2)
    one.write("A4", "Loan", S["bold"])
    one.write("B4", "L0006789", S["inp"]("@"))
    one.data_validation("B4", {"validate": "list", "source": f"=Loans!$A$6:$A${5 + N}"})
    b.formula(one, 3, 2, f"=INDEX(Loans!$B$6:$B${5 + N},MATCH(B4,Loans!$A$6:$A${5 + N},0))", S["note"])
    one.write("A5", "Quarter (0 to 12)", S["bold"])
    one.write("B5", 4, S["inp"]("0"))
    one.data_validation("B5", {"validate": "integer", "criteria": "between", "minimum": 0, "maximum": 12})
    b.formula(one, 4, 2, '="Scenario: "&scenario_pick&IF(severity=1,""," at "&TEXT(severity,"0%")&" severity")', S["note"])
    for j, t in enumerate(["Step", "Value", "In words"]):
        one.write(6, j, t, S["h"])
    r = 7
    for g, cs in CALC[1:]:
        one.merge_range(r, 0, r, 2, g, S["sec"])
        r += 1
        for k, head, words, _, nf in cs:
            one.write(r, 0, head, b.f(text_wrap=True))
            b.formula(one, r, 1, f"=INDEX({C(k)},(MATCH($B$4,Loans!$A$6:$A${5 + N},0)-1)*13+$B$5+1)", S["key"](nf))
            one.write(r, 2, words, b.f(text_wrap=True, indent=1))
            r += 1
    for j, t in enumerate(["Quarter", "LVR", "PD", "LGD", "Loss $"]):
        one.write(6, 4 + j, t, S["h"])
    for q in range(H + 1):
        one.write(7 + q, 4, q, S["out"]("0"))
        for j, (k, nf) in enumerate([("lvr", PCT1), ("pd", PCT2), ("lgdn", PCT2), ("eln", "#,##0")]):
            b.formula(one, 7 + q, 5 + j, f"=INDEX({C(k)},(MATCH($B$4,Loans!$A$6:$A${5 + N},0)-1)*13+$E{8 + q}+1)", S["out"](nf))
    b.formula(one, 7 + H + 1, 8, f"=SUM(I9:I{8 + H})", S["key"]("#,##0"))
    one.write(7 + H + 1, 7, "Total", S["bold"])
    c = wb.add_chart({"type": "line"})
    for k, nm, colr, y2 in [("F", "LVR", "#5B7DB1", 0), ("G", "PD this quarter (right)", "#C75D4D", 1), ("H", "LGD (right)", PURPLE, 1)]:
        c.add_series({"name": nm, "categories": f"='One loan'!$E$8:$E${8 + H}", "values": f"='One loan'!${k}$8:${k}${8 + H}",
                      "line": {"color": colr, "width": 2.25}, "y2_axis": y2})
    c.set_title({"name": "This loan through the scenario", "name_font": {"size": 12}})
    c.set_y_axis({"num_format": "0%", "major_gridlines": {"visible": True, "line": {"color": "#E5E5E5"}}})
    c.set_y2_axis({"num_format": "0%"})
    c.set_x_axis({"name": "Quarter"})
    c.set_legend({"position": "bottom"})
    c.set_size({"width": 480, "height": 280})
    one.insert_chart(7 + H + 3, 4, c)
    one.freeze_panes(7, 0)

    # ---------------- Practice and Answers
    heading(practice, "Practice: do one loan yourself", "Fill in the yellow column. Type formulas, not just numbers. The next column tells you if you are "
            "right (within 0.5%). Later steps use your earlier answers. Stuck? The method is on the right, and the Answers tab has it all worked.", 4)
    practice.set_row(1, 46)
    practice.merge_range("A4:E4", "The borrower and the shock", S["sec"])
    given = [
        ("Balance $", 540000, MONEY), ("Property value today $ (a house)", 720000, MONEY), ("Loan rate today %", 6.2, NUM2),
        ("Months left", 324, "0"), ("Gross income $/year", 150000, MONEY), ("Savings, offset and redraw $", 34000, MONEY),
        ("   of which redraw available $", 10000, MONEY), ("Job sensitivity (full-time employee)", 1.1, "0.0"),
        ("Credit score", 780, "0"), ("LMI (1 = yes)", 0, "0"), ("Cash rate change (points)", 1.0, "0.0"),
        ("Unemployment change (points)", 4.0, "0.0"), ("House prices at default", -0.30, "0%"), ("House prices when sold, a year later", -0.35, "0%"),
        ("Still performing at the start of this quarter", 0.97, "0%"), ("Yearly PD today (for the capital blend)", 0.01, "0%"),
        ("LGD today (for the capital blend)", 0.03, "0%"),
    ]
    G = {}
    keys = "bal value rate term income liquid redraw sens score lmi dcash du p_def p_sale alive pd0 lgd0".split()
    for i, ((lab, v, nf), k) in enumerate(zip(given, keys)):
        practice.write(4 + i, 1, lab, S["out"]())
        practice.write(4 + i, 2, v, S["out"](nf))
        G[k] = f"Practice!$C${5 + i}"
    steps = [
        ("A. What the scenario does to the borrower", None, None, None, None),
        ("rate", "New loan rate %", "={rate}+{dcash}", NUM2, "Today's rate plus the cash rate change. The loan is variable, so it moves at once."),
        ("pmt0", "Repayment today $/month", "=PMT({rate}/1200,{term},-{bal})", MONEY, "PMT(yearly rate / 1200, months left, -balance)."),
        ("pmt", "New repayment $/month", "=PMT(<rate>/1200,{term},-{bal})", MONEY, "The same formula at the new rate."),
        ("dsr", "DSR", "=<pmt>*12/{income}", PCT1, "12 repayments / gross income."),
        ("shock", "Rise in the repayment", "=<pmt>/<pmt0>-1", PCT1, "New / old - 1."),
        ("vdef", "Property value at default $", "={value}*(1+{p_def})", MONEY, "Today's value after the price fall."),
        ("lvr", "LVR", "={bal}/<vdef>", PCT1, "Balance / value. Above 100% is negative equity."),
        ("B. Probability of default: add up the log-odds, then convert", None, None, None, None),
        ("z1", "Serviceability", "=pd_dsr*MAX(<dsr>-pd_dsr_from,0)", "0.000", "6.0 x (DSR - 30%), not below 0."),
        ("z2", "Repayment rise", "=pd_shock*<shock>", "0.000", "1.0 x the rise in the repayment."),
        ("z3", "Job loss", "=pd_unemployment*{du}*{sens}", "0.000", "0.15 x unemployment change x job sensitivity."),
        ("z4", "Thin equity plus negative equity", "=pd_thin*MAX(<lvr>-0.8,0)+pd_negeq*MAX(<lvr>-1,0)", "0.000", "1.5 x (LVR - 80%) plus 1.5 x (LVR - 100%)."),
        ("z5", "Double trigger", "=IF(AND(<lvr>>1,OR(<dsr>>pd_double_dsr,{du}*{sens}>pd_double_unemp)),pd_double,0)", "0.000", "0.35 if LVR is above 100% AND (DSR above 40% OR job shock above 1)."),
        ("z6", "Savings", "=pd_buffer*LN(1+{liquid}/<pmt>)", "0.000", "-0.30 x LN(1 + savings / new repayment). It is negative: savings protect."),
        ("z", "Total log-odds", "=pd_intercept+<z1>+<z2>+<z3>+<z4>+<z5>+<z6>", "0.000", "Intercept (Settings tab, about -5.787) plus the six terms."),
        ("pd", "PD this quarter", "=1/(1+EXP(-<z>))", PCT2, "1 / (1 + EXP(-total))."),
        ("def", "Chance of default in this quarter", "={alive}*<pd>", PCT2, "Must still be performing to default: 97% x PD."),
        ("C. Exposure at default", None, None, None, None),
        ("ead", "EAD $", "={bal}+{bal}*<rate>/1200*3+0.75*{redraw}", MONEY, "Balance + 3 months of interest at the new rate + 75% of the redraw."),
        ("D. Loss given default", None, None, None, None),
        ("vs", "Value when sold $", "={value}*(1+{p_sale})", MONEY, "Use the price a year later, not the price at default."),
        ("net", "Net sale proceeds $", "=<vs>*0.9*0.97-<vs>*0.02", MONEY, "Value x 90% (forced-sale discount) x 97% (sale costs), less 2% of value (holding costs)."),
        ("pv", "Recovery, discounted $", "=<net>/(1+<rate>/100)", MONEY, "One year back at the new loan rate."),
        ("short", "Shortfall $", "=MAX(<ead>-<pv>,0)", MONEY, "EAD - recovery."),
        ("ps", "Chance of a forced sale", "=1/(1+EXP(-(-0.85+6*(<ead>/<vdef>-0.8))))", PCT1, "1 / (1 + EXP(-(-0.85 + 6 x (EAD / value at default - 80%))))."),
        ("lgd", "LGD", "=<ps>*<short>/<ead>+(1-<ps>)*0.01", PCT2, "Chance of sale x shortfall / EAD + chance of no sale x 1%."),
        ("E. Expected loss", None, None, None, None),
        ("el", "Expected loss this quarter $", "=<def>*<ead>*<lgd>", "#,##0", "Chance of default x EAD x LGD."),
        ("F. Capital for this loan", None, None, None, None),
        ("pdc", "Capital PD", "=0.25*(1-(1-<pd>)^4)+0.75*{pd0}", PCT2, "25% x yearly stressed PD + 75% x today's yearly PD. Yearly = 1 - (1 - PD)^4."),
        ("lgdc", "Capital LGD", "=MAX(0.25*<lgd>+0.75*{lgd0},0.1)", PCT2, "Same blend, but never below 10%."),
        ("k", "K", "=<lgdc>*(NORMSDIST((NORMSINV(<pdc>)+SQRT(0.15)*NORMSINV(0.999))/SQRT(0.85))-<pdc>)", PCT2,
         "LGD x (NORMSDIST((NORMSINV(PD) + SQRT(0.15) x NORMSINV(0.999)) / SQRT(0.85)) - PD)."),
        ("rw", "Risk weight, after scaling", "=<k>*12.5*1.4*1.1", PCT1, "K x 12.5 x 1.4 x 1.1."),
        ("G. The whole book: SEVERE at quarter 4 ($m)", None, None, None, None),
        ("c0", "Starting CET1 capital", "=0.11*3751.2", "#,##0.0", "11% of starting RWA of 3,751.2."),
        ("r4", "CET1 ratio in quarter 4", f"=(<c0>-{BOOK_Q4[0]})/{BOOK_Q4[1]}", PCT2, f"Losses so far {BOOK_Q4[0]}, RWA now {BOOK_Q4[1]:,}. (Capital - losses) / RWA."),
        ("r4a", "Ratio if only the losses had happened", f"=(<c0>-{BOOK_Q4[0]})/3751.2", PCT2, "Keep RWA at 3,751.2."),
        ("r4b", "Ratio if only RWA had risen", f"=<c0>/{BOOK_Q4[1]}", PCT2, "Keep capital at the start. Which squeeze was bigger?"),
        ("H. Why did the loss change? Base loss 100; stress triples PD and doubles LGD", None, None, None, None),
        ("s1", "Loss under stress", "=100*3*2", "0", "They multiply."),
        ("s2", "Share of the rise due to PD", "=((300-100)+(600-200))/2", "0", "Average of changing PD first (+200) and changing it second (+400)."),
        ("s3", "Share of the rise due to LGD", "=((200-100)+(600-300))/2", "0", "Same idea: first (+100), second (+300). The two shares must add to 500."),
    ]
    heading(ans, "Answers", "Try the Practice tab first. These are live formulas: click a cell to see how it is done.", 3)
    for ws, hs in ((practice, ["Step", "Work out", "Your answer", "Check", "How"]), (ans, ["Step", "Work out", "Answer", "Formula"])):
        rr = 22 if ws is practice else 3
        for j, t in enumerate(hs):
            ws.write(rr, j, t, S["h"])
    pr, ar, num, ref = 23, 4, 0, {}
    for row in steps:
        if row[1] is None:
            practice.merge_range(pr, 0, pr, 4, row[0], S["sec"])
            ans.merge_range(ar, 0, ar, 3, row[0], S["sec"])
        else:
            k, lab, tpl, nf, how = row
            num += 1
            fm = re.sub(r"\{(\w+)\}", lambda m: G[m[1]], tpl)
            fm = re.sub(r"<(\w+)>", lambda m: f"C{ref[m[1]]}", fm)
            ref[k] = ar + 1
            practice.write(pr, 0, num, S["out"]("0"))
            practice.write(pr, 1, lab, S["bold"])
            practice.write_blank(pr, 2, None, S["inp"](nf))
            b.formula(practice, pr, 3, f'=IF(C{pr + 1}="","",IF(ABS(C{pr + 1}-Answers!C{ar + 1})<=0.005*ABS(Answers!C{ar + 1})+0.000001,"Correct","Look again"))', S["bold"])
            practice.write(pr, 4, how, b.f(text_wrap=True, indent=1))
            practice.set_row(pr, 30 if len(how) > 66 else 16)
            ans.write(ar, 0, num, S["out"]("0"))
            ans.write(ar, 1, lab, S["bold"])
            b.formula(ans, ar, 2, fm, S["key"](nf))
            ans.write_string(ar, 3, fm, b.f(font_color="#666666"))
        pr += 1
        ar += 1
    n_steps = num
    practice.conditional_format(23, 3, pr, 3, {"type": "cell", "criteria": "==", "value": '"Correct"', "format": wb.add_format({"bg_color": GOOD})})
    practice.conditional_format(23, 3, pr, 3, {"type": "cell", "criteria": "==", "value": '"Look again"', "format": wb.add_format({"bg_color": BAD})})
    practice.freeze_panes(3, 0)

    pr += 1
    practice.merge_range(pr, 0, pr, 4, "Experiments: predict first, then change one thing and read the Results tab", S["sec"])
    for j, t in enumerate(["ID", "Do this (start from SEVERE, severity 100%, default settings)", "Loss: your guess", "CET1 low: guess", "What did you learn? Undo the change afterwards."]):
        practice.write(pr + 1, j, t, S["h"])
    practice.set_row(pr + 1, 32)
    ar += 1
    ans.merge_range(ar, 0, ar, 3, "Experiments (20 loans). Reference: SEVERE with default settings gives a loss of "
                    f"${REF['loss']:,.0f} ({REF['rate']:.2%}) and a lowest CET1 ratio of {REF['low']:.2%} in quarter {REF['low_q']}.", S["sec"])
    for j, t in enumerate(["ID", "Experiment", "Loss $ and lowest CET1", "What it teaches"]):
        ans.write(ar + 1, j, t, S["h"])
    for i, (eid, name, todo, _, rs, lesson) in enumerate(ex):
        practice.write(pr + 2 + i, 0, eid, S["bold"])
        practice.write(pr + 2 + i, 1, f"{name}. {todo}", b.f(text_wrap=True))
        practice.set_row(pr + 2 + i, 30 if len(name + todo) < 88 else 58)
        practice.write_blank(pr + 2 + i, 2, None, S["inp"](MONEY))
        practice.write_blank(pr + 2 + i, 3, None, S["inp"](PCT2))
        practice.write_blank(pr + 2 + i, 4, None, S["inp"]("@"))
        ans.write(ar + 2 + i, 0, eid, S["bold"])
        ans.write(ar + 2 + i, 1, name, S["bold"])
        ans.write(ar + 2 + i, 2, f"${rs['loss']:,.0f}, {rs['low']:.2%}", S["key"]())
        ans.write(ar + 2 + i, 3, lesson, S["text"])
        ans.set_row(ar + 2 + i, 30)

    # ---------------- Engine check
    heading(chk, "Does the spreadsheet match the Python engine?", "Expected loss per loan over 12 quarters. The engine column is stored from a run of the "
            "project's code with default settings and severity 100%, so it only matches then. Small gaps (under 0.3%) are Excel and Python rounding a 5 differently in the price path.", 5)
    chk.set_row(1, 32)
    chk.write("A4", "Scenario", S["bold"])
    b.formula(chk, 3, 1, "=scenario_pick", S["key"]())
    for j, t in enumerate(["Loan", "Who", "This workbook $", "Python engine $", "Difference $", "Match?"]):
        chk.write(4, j, t, S["h"])
    pids = list(presets_paths)
    for j, sid in enumerate(pids):
        chk.write(4, 7 + j, sid, S["h"])
        for i in range(N):
            chk.write(5 + i, 7 + j, SAMPLE_RES[sid]["by_loan"][i], S["out"]("#,##0.00"))
        chk.write(6 + N, 7 + j, SAMPLE_RES[sid]["low"], S["out"](PCT2))
    chk.write(3, 7, "Stored engine results, all scenarios", S["sec"])
    end = xl_col_to_name(6 + len(pids))
    for i, lid in enumerate(SAMPLE):
        x = 6 + i
        chk.write(x - 1, 0, lid, S["out"]())
        chk.write(x - 1, 1, SAMPLE[lid], S["out"]())
        b.formula(chk, x - 1, 2, f"=SUMIFS({C('eln')},{C('loan')},A{x})", S["out"]("#,##0.00"))
        b.formula(chk, x - 1, 3, f'=IFERROR(INDEX($H{x}:${end}{x},MATCH(scenario_pick,$H$5:${end}$5,0)),"n/a")', S["out"]("#,##0.00"))
        b.formula(chk, x - 1, 4, f'=IF(ISNUMBER(D{x}),C{x}-D{x},"n/a")', S["out"]("0.00"))
        b.formula(chk, x - 1, 5, f'=IF(ISNUMBER(E{x}),IF(ABS(E{x})<=MAX(1,0.003*D{x}),"Yes","No"),"n/a")', S["bold"])
    chk.write(6 + N, 0, "Lowest CET1 ratio", S["bold"])
    b.formula(chk, 6 + N, 2, "=Results!B15", S["key"](PCT2))
    b.formula(chk, 6 + N, 3, f'=IFERROR(INDEX($H${7 + N}:${end}${7 + N},MATCH(scenario_pick,$H$5:${end}$5,0)),"n/a")', S["key"](PCT2))

    # ---------------- Start here
    start.set_row(0, 28)
    start.write(0, 0, "A mortgage stress test in Excel", S["title"])
    rows = [
        ("What this is", "The core of the project, rebuilt as ordinary Excel formulas: scenario, PD, EAD, LGD, expected loss and capital. No Python and no macros. "
         "It gives the same answers as the Python engine for the same 20 loans (see the Engine check tab)."),
        ("The chain", "The economy gets worse > repayments rise, homes lose value, jobs go > some borrowers stop paying (PD) > the bank is owed an amount (EAD) and "
         "loses part of it (LGD) > PD x EAD x LGD is the expected loss > losses eat capital, while riskier loans need more of it."),
        ("Order to use it", "1. One loan: read down the page and say each step aloud.\n2. Practice: do the same yourself, with checks.\n3. Scenario and Settings: run the experiments listed under Practice.\n"
         "4. Results: tell the story of the 20 loans in two sentences.\n5. A blank workbook: rebuild it from the recipe in 3-rebuild-in-excel.md."),
        ("Colours", "Yellow cells with blue text are inputs you can change. Everything else is a formula or a label."),
        ("Tabs", "Practice: exercises.  One loan: the chain for one borrower.  Results: all 20 loans.  Scenario and Settings: the inputs.  Loans and Calc: the data and the workings.  "
         "Engine check: proof against the Python code.  Answers: worked solutions."),
        ("Safe to break", "Keep a clean copy. If something goes wrong, download the file again."),
        ("Honest limits", "The loans are made up. The PD, EAD and LGD settings are mostly judgement, not estimated from real defaults. The 20 loans were picked to show different "
         "risks, so their totals say nothing about the 50,000. The 'pay out surplus capital' rule on the dashboard is left out here."),
        ("How it was made", "Built with AI help (Claude) from the project's own code and settings. The project's design choices were directed and reviewed by its owner."),
        ("Work data", "Practise with the made-up loans only. Do not paste customer or employer data into this file or into an AI tool without permission."),
    ]
    for i, (k, v) in enumerate(rows):
        start.write(2 + i, 0, k, b.f(bold=True, valign="top", font_color=PURPLE))
        start.write(2 + i, 1, v, S["text"])
        start.set_row(2 + i, 14 * (sum(1 + len(p) // 100 for p in v.split("\n"))) + 8)

    for ws in wb.worksheets():
        ws.set_landscape()
        ws.fit_to_pages(1, 0)
    wb.close()
    return n_steps


# ----------------------------------------------------------------------------
# Recalculate with LibreOffice and compare
# ----------------------------------------------------------------------------
def recalc(path) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        bare = os.path.join(tmp, os.path.basename(path))
        load_workbook(path).save(bare)                    # drops stored results, so LibreOffice must recalculate
        subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp}/profile", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                        "--outdir", f"{tmp}/out", bare], check=True, capture_output=True, timeout=120)
        wb = load_workbook(os.path.join(tmp, "out", os.path.basename(path)), data_only=True)
        return {(ws.title, c.coordinate): c.value for ws in wb for row in ws.iter_rows() for c in row if c.value is not None}


def compare(vals, want) -> tuple[float, float]:
    """Largest gap in any loan's loss (as a share of that loss, ignoring gaps under $1) and in any quarter's CET1 ratio."""
    gap = [(abs(vals[("Engine check", f"C{6 + i}")] - v), v) for i, v in enumerate(want["by_loan"])]
    loss = max(g / v if g > 1 else 0.0 for g, v in gap)
    cet = max(abs(vals[("Results", f"K{22 + q}")] - v) for q, v in enumerate(want["cet1"]))
    return loss, cet


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="also rebuild and compare every scenario and experiment")
    args = ap.parse_args()
    full, small, cfg = engine()
    paths, ex = experiments(small, cfg)
    SAMPLE_RES = {k: result(small, p) for k, p in paths.items()}
    REF = SAMPLE_RES["SEVERE"]
    FULL = {}
    for sid, p in paths.items():
        r = ch.run_state_paths(full, p)
        h = el.headline({sid: r}).iloc[0]
        FULL[sid] = [sid, h["el_net_$m"], h.loss_rate_net, h.pd_12q, h.lgd_net, h.lmi_hgs_share_of_gross_loss, h.rwa_peak_change, h.cet1_trough, h.trough_quarter]
        if sid == "SEVERE":
            q4 = r.capital[r.capital.quarter <= 4]
            BOOK_Q4 = (round(q4.el.sum() / 1e6, 1), round(q4.rwa.iloc[-1] / 1e6, 1))
        del r
    build(OUT, full, small, cfg, paths, ex)
    vals = recalc(OUT)
    n = build(OUT, full, small, cfg, paths, ex, cache=vals)
    errs = [k for k, v in vals.items() if isinstance(v, str) and v.startswith("#")]
    print(f"wrote {OUT}: {n} practice steps, {len(errs)} formula errors {errs[:5]}")
    print("SEVERE   largest gap: loss per loan %.4f%%, CET1 ratio %.6f" % ((lambda a, c: (a * 100, c))(*compare(vals, REF))))
    if args.check:
        jobs = [(k, {"scenario_pick": k}, v) for k, v in SAMPLE_RES.items()] + [(e[0], e[3], e[4]) for e in ex]

        def one_job(job):
            with tempfile.TemporaryDirectory() as t:
                p = os.path.join(t, "v.xlsx")
                build(p, full, small, cfg, paths, ex, overrides=job[1])
                return job[0], compare(recalc(p), job[2])
        with ThreadPoolExecutor(4) as pool:
            for name, (a, c) in pool.map(one_job, jobs):
                print(f"{name:9s}largest gap: loss per loan {a:.3%}, CET1 ratio {c:.6f}  {'ok' if a < 0.003 and c < 2e-4 else 'CHECK'}")
