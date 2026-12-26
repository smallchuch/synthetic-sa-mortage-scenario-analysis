# Workbook: concepts, questions and challenges

Fourteen topics, in the order the engine runs. Start with [README.md](README.md): it has the
study plan, the Copilot prompts and a checklist to tick off.

**How each topic is laid out**

| Part | ID | What to do |
|---|---|---|
| Concepts | | Read, then explain each one out loud without looking |
| Questions | `4.Q1` | Answer in writing, in your own words, before checking |
| Code reading | `4.R1` | Open the named function and answer from the code, not from the docs |
| Hands-on | `4.H1` | Small. Predict the result first, then run it. Needs Python, except where it says "by hand" |
| Interview | `4.I1` | Answer aloud in under two minutes |

Every ID has an answer check in [answers.md](answers.md). Try first, then check.

**The lab.** Python snippets assume the ready-made session below, which loads the book, sets up
the engine and runs `base` and `severe` for you (about 15 seconds). It never edits the code, so
you cannot break anything:

```powershell
python -i docs/learning/lab.py
```

**Numbers.** Everything here comes from a synthetic book and placeholder models. Results move when
the settings in the `*_config.json` files change, so trust what your own run prints over any number
written in a document.

**Topics:**
[0 Map](#0-the-map-of-the-repo) ·
[1 Loan book](#1-the-loan-book) ·
[2 SA2 geography](#2-sa2-geography) ·
[3 Scenarios](#3-scenario-design) ·
[4 PD](#4-probability-of-default-pd) ·
[5 EAD](#5-exposure-at-default-ead) ·
[6 LGD](#6-loss-given-default-lgd) ·
[7 Expected loss](#7-expected-loss-and-attribution) ·
[8 Capital](#8-capital) ·
[9 Challenge](#9-challenge-and-reverse-stress-testing) ·
[10 Monte Carlo](#10-monte-carlo-not-in-the-repo) ·
[11 Dashboard](#11-the-dashboard) ·
[12 Code and tests](#12-code-patterns-and-tests) ·
[13 Model risk](#13-model-risk-and-telling-the-story) ·
[Capstones](#capstones)

---

## 0. The map of the repo

**Concepts**

- **The chain.** Scenario, then loan drivers, then PD, EAD and LGD, then expected loss, then capital. Everything else feeds this chain or displays it.
- **Loan-quarter table.** The engine's working unit: one row per performing loan per quarter. Each stage only adds columns to it.
- **Code holds the method, JSON holds the judgement.** Numbers someone could argue with sit in a `*_config.json` file with a `_why` note.
- **Swappable model.** Anything with a `name` and a `predict` method can replace the PD, EAD or LGD model.
- **Generated data is not committed.** The code plus a fixed seed *is* the data.
- **Two horizons.** The engine's scripts run 12 quarters. The dashboard runs 20.

**Questions**

- **0.Q1** Name the stages in order from loan book to CET1 ratio, and the file that owns each.
- **0.Q2** Why work at one row per loan per quarter, and not one row per loan?
- **0.Q3** You swap in your own PD model. Which files change and which stay the same?
- **0.Q4** Someone edits the SEVERE unemployment peak in `scenario_presets.json`. Which outputs change and which do not?

**Code reading**

- **0.R1** Read only the docstrings at the top of `scenarios.py`, `pd_model.py`, `lgd_ead.py`, `expected_loss.py` and `challenge.py` in `stress_engine/`. Write one sentence for each.
- **0.R2** In `stress_engine/expected_loss.py`, start at `Setup.run` and follow the calls down until you reach `project_drivers`. List every function on the way.
- **0.R3** Where is the 20-quarter horizon set, and how does it reach the engine without changing the engine's default?

**Hands-on**

- **0.H1** Print the headline for both scenarios. Before you run it, guess the SEVERE loss rate and the CET1 trough.
  ```python
  el.headline({"BASE": base, "SEVERE": severe}).T
  ```
- **0.H2** Follow one loan through a stress. Explain what moves in each column and why.
  ```python
  cols = ["quarter", "rate", "repayment", "dsr", "lvr", "pd_q", "survival", "ead", "lgd_net", "el_net", "risk_weight"]
  severe.loan_quarter.query("loan_id == 'L0006789'")[cols].round(4)
  ```

**Interview**

- **0.I1** "Walk me through your project in 60 seconds."
- **0.I2** "Your data is fake, so your results mean nothing." Respond.

---

## 1. The loan book

**Concepts**

- **LVR** (loan-to-value ratio): balance / property value. Above 100% is negative equity.
- **DSR** (debt service ratio): yearly repayments / gross income. **DTI**: total debt / income.
- **Serviceability buffer**: new loans are tested at a rate above the actual one, so borrowers have room for rate rises.
- **Fixed-rate cliff and interest-only cliff**: the repayment jumps when the fixed or interest-only period ends.
- **Offset and redraw**: savings linked to the loan, and extra repayments the borrower can take back out.
- **LMI** (lenders mortgage insurance): covers the lender, not the borrower, usually above 80% LVR.
- **Vintage and seasoning**: the year a loan was written, and its age in months.
- **Arrears and default**: default here means 90 or more days past due.
- **Calibration anchor**: a public number the synthetic book is made to match.

**Questions**

- **1.Q1** Why does a mortgage normally need two things to go wrong before the lender loses money?
- **1.Q2** Sort these into "can they pay?" and "is the debt covered?": DSR, LVR, months of buffer, LMI, industry, dwelling type.
- **1.Q3** Why are the 2025 and 2026 vintages the riskiest in the book? Give two reasons.
- **1.Q4** A variable-rate and a fixed-rate borrower both face +200bp. When does each feel it?
- **1.Q5** What does the serviceability test do to incomes in the synthetic book, and why does it hold DTI down?

**Code reading**

- **1.R1** In `generate()` in `data_generation/generate_sa_mortgages.py`, list the order in which things are drawn. Why must location come first and income after loan size?
- **1.R2** Find the arrears score near the end of `generate()`. Which later piece of the engine has the same shape?
- **1.R3** Read `SCHEMA_SQL` and `VIEWS_SQL`. How do loans, borrowers, properties and SA2s join, and which view does the engine read?
- **1.R4** What does `rng = np.random.default_rng(seed)` buy you?

**Hands-on**

- **1.H1** Predict which way each column goes with vintage, then check.
  ```python
  import sqlite3
  con = sqlite3.connect("output/sa_mortgages.sqlite")
  pd.read_sql("SELECT origination_year, AVG(current_lvr) AS lvr, AVG(dsr_gross) AS dsr, AVG(current_lvr > 1) AS neg_equity "
              "FROM loans GROUP BY origination_year", con).round(3)
  ```
- **1.H2** How many loans carry two or more of the four risk flags? Read `risk_layers` first to see what they are.
  ```python
  pdm.risk_layers(book, areas).layers.value_counts().sort_index()
  ```
- **1.H3** Same connection, a second query: average balance and arrears share by dwelling type.
  ```python
  pd.read_sql("""SELECT dwelling_type, COUNT(*) AS loans, AVG(current_balance) AS avg_balance,
                        AVG(arrears_bucket >= 30) AS share_30_plus
                 FROM v_loan_book GROUP BY dwelling_type""", con)
  ```

**Interview**

- **1.I1** "Which loans in this book would you worry about first?"
- **1.I2** "How would you convince me the synthetic book is realistic enough?"

---

## 2. SA2 geography

**Concepts**

- **ASGS nesting**: SA2 (suburb-sized) sits exactly inside SA3, then SA4, then state. South Australia has 7 SA4s.
- **HPI beta**: how hard a suburb's prices move when the state moves. 1.2 means a 20% larger fall.
- **Unemployment gap**: each SA2 keeps its gap to the state rate, and the gap widens as the state rate rises.
- **Maturity**: how established a suburb's owners are. Low maturity means younger buyers, newer loans, higher LVR.
- **Risk layering**: several risks landing on the same borrower or suburb.
- **Choropleth traps**: map rates not counts, fit the colour scale to the data, grey out small samples.
- **Signal or noise**: shuffle loans across suburbs to see how much variation chance alone produces.

**Questions**

- **2.Q1** Why SA2 and not SA4 as the primary geography? What do you lose by going finer?
- **2.Q2** State prices fall 35%. What happens in an SA2 with beta 1.2?
- **2.Q3** State unemployment goes from 4.7% to 10%. An SA2 sits at 6.0% today. What is its stressed rate? Use the `to_sa2` rule.
- **2.Q4** Which parts of the geography are real and which are invented?
- **2.Q5** The map shows losses concentrated in Adelaide's north. Is that a finding? Be careful.

**Code reading**

- **2.R1** In `build()` in `data_generation/build_sa2_areas.py`, how is price tied to distance from the CBD, and unemployment tied to price?
- **2.R2** What does `_weighted_rescale` protect, and why does it matter?
- **2.R3** In `mapping/choropleth.py`, explain `signal_share` in three sentences.
- **2.R4** Why does `sa2_points` in `mapping/geo.py` use `representative_point()` and not the centroid?

**Hands-on**

- **2.H1** Where does the SEVERE loss land? Look for what the worst suburbs share.
  ```python
  s = el.by_sa2(severe, book, areas)
  s[["sa2_name", "loans", "loss_rate_net", "pd_12q", "lgd_net", "maturity", "unemployment_rate_now", "hpi_beta"]].head(10)
  el.concentration_curve(s)
  ```
- **2.H2** Spot the gap. The scenario says state prices fall 35%. Is that the average fall across the loans in the book?
  ```python
  book.merge(areas[["sa2_code", "hpi_beta"]], on="sa2_code").hpi_beta.mean()
  ```
  What does the answer imply, and how would you fix it?
- **2.H3** Draw the maps and read the noise check printed for each one (PowerShell, not the lab): `python mapping/choropleth.py`

**Interview**

- **2.I1** "What would change if you plugged in real suburb data, and how would you do it?"
- **2.I2** "Your map shows a pattern. How do you know it isn't noise?"

---

## 3. Scenario design

**Concepts**

- **Scenario, not forecast**: a coherent "what if", chosen to hurt. No probability is attached.
- **Severe but plausible**: bad enough to matter, believable enough to act on.
- **Path, not point**: timing drives losses, because defaults, repricing and sales all happen at different times.
- **Anchor**: today's value, where every path starts.
- **Ramp**: a peak, the quarters to reach it, and a recovery rate. **Keypoints** draw shapes a ramp cannot.
- **Severity dial**: blend between baseline and stress. 0 is baseline, 1 is the stress, 1.5 is half as bad again.
- **Coherence**: the variables must tell one story. Rates rarely keep rising while unemployment surges and inflation is low.
- **Historical and hypothetical scenarios**, and **reverse** ones that start from failure (topic 9).

**Questions**

- **3.Q1** What is the difference between a baseline, an adverse scenario and a severe scenario? Why report stress relative to baseline?
- **3.Q2** Which of the four macro variables does not affect losses in this engine? Why keep it?
- **3.Q3** SEVERE raises the cash rate before cutting it. What story is that, and why is the order bad for borrowers?
- **3.Q4** "House prices recover 4% a quarter." 4% of what?
- **3.Q5** Name two links between macro variables that a macro model would estimate and this project sets by judgement.
- **3.Q6** Why does `check()` warn and not raise an error?

**Code reading**

- **3.R1** Read `variable_path` in `stress_engine/scenarios.py`. Explain each of `shock`, `ramp`, `recovery` and `level`.
- **3.R2** Why are `PathSpec` and `Scenario` frozen dataclasses? What does `customise` return?
- **3.R3** What happens to a variable's keypoints when you `customise` its peak? Why?
- **3.R4** Find `peak_is_level`. Which variables are given as a level and which as a change?

**Hands-on**

- **3.H1** By hand: BASE house prices have peak -0.03, 6 quarters to peak, recovery 0.04. What is the change at quarter 3 and at quarter 8? Then check:
  ```python
  sc.build_paths(cfg.presets["BASE"], cfg.anchors)[["quarter", "sa_hpi_change_from_now"]]
  ```
- **3.H2** Build an incoherent scenario on purpose and see whether the checks catch it.
  ```python
  mine = sc.customise(cfg.presets["BASE"], sa_unemployment_rate={"peak": 8.5, "quarters_to_peak": 6})
  sc.check(sc.build_paths(mine, cfg.anchors))
  ```
- **3.H3** Predict first: at half the severity, is the loss half as big?
  ```python
  bp, sp = (sc.build_paths(cfg.presets[k], cfg.anchors) for k in ("BASE", "SEVERE"))
  half = ch.run_state_paths(setup, sc.blend(bp, sp, 0.5))
  half.loan_quarter.el_net.sum() / severe.loan_quarter.el_net.sum()
  ```
- **3.H4** Write your own scenario: one paragraph of story first, then a peak and timing for each variable, then run it with `setup.run(mine)`. Does the ranking against SEVERE match your gut?

**Interview**

- **3.I1** "How did you choose your severe scenario, and how do you know it is plausible?"
- **3.I2** "Why not just replay the early 1990s recession?"

---

## 4. Probability of default (PD)

**Concepts**

- **PD**: the chance a performing loan reaches 90+ days past due in a period.
- **Logistic model**: add up risk points on the log-odds scale, then squash the total into 0 to 1.
- **Odds and odds ratio**: a coefficient b multiplies the *odds* by exp(b x change). It does not add b to the PD.
- **Conditional and cumulative PD**: `pd_q` assumes the loan survived so far. `default_in_q` does not. `cum_pd` is 1 minus survival.
- **Calibration**: solve the intercept so today's average matches a target. Level moves, ranking does not.
- **Point-in-time and through-the-cycle**: PD that moves with the economy, and PD averaged over it.
- **Double trigger**: cannot pay *and* cannot sell for enough. An extra term on top of the separate ones.
- **Discrimination and calibration as tests**: does the model rank borrowers correctly, and is the level right?

**Questions**

- **4.Q1** How does a rise in the cash rate reach a borrower's PD? Trace every step.
- **4.Q2** By hand: quarterly PDs are 1%, 2% and 3%. What is the cumulative PD, and `default_in_q` for quarter 3?
- **4.Q3** By hand: a coefficient of 0.20 per point of unemployment, a rise of 3 points, sensitivity 1.0. What are the odds multiplied by? Why say odds and not PD?
- **4.Q4** Why is a loan already 90+ days behind left out of the projection?
- **4.Q5** Why would dividing an annual PD by four be wrong? When does it matter?
- **4.Q6** Why does negative equity alone get a small coefficient in Australia?
- **4.Q7** The buffer is recalculated each quarter. What does it capture and what does it miss? Check what `liquid` does in `project_drivers`.

**Code reading**

- **4.R1** In `project_drivers` (`stress_engine/pd_model.py`), find where a fixed loan reprices. What rate does it move to?
- **4.R2** What happens to an interest-only loan when its term expires?
- **4.R3** Read `LogisticPD.contributions`. List the terms, and say which can never be negative.
- **4.R4** Explain how `calibrate` finds the intercept. Why is bisection safe here?
- **4.R5** Match each line that creates `survival`, `default_in_q` and `cum_pd` in `run_paths` to its formula.

**Hands-on**

- **4.H1** By hand or in a spreadsheet: a $500,000 loan with 300 months left. What is the repayment at 6%, 7% and 8%? What is the percentage rise? Check:
  ```python
  [round(float(pdm._annuity(500_000.0, r, 300)), 2) for r in (6.0, 7.0, 8.0)]
  ```
- **4.H2** One borrower, each shock alone and then all together. Multiply the four single odds multiples yourself. Why does "all together" not match?
  ```python
  pdm.teaching_example(pd_model)
  ```
- **4.H3** Explain one PD line by line. Which terms rose most between quarters 1 and 8, and which one fell?
  ```python
  x = severe.loan_quarter.query("loan_id == 'L0006789' and quarter in (1, 8)")
  pd_model.contributions(x).T.round(3)
  ```
- **4.H4** Swap the model for one that ignores the economy. Predict what happens to BASE and SEVERE losses.
  ```python
  flat = pdm.FunctionPD("flat", lambda d: np.full(len(d), 0.0025))
  s2 = el.Setup.build(book, areas, cfg.anchors, flat, ead, lgd)
  fb, fs = s2.run(cfg.presets["BASE"]), s2.run(cfg.presets["SEVERE"])
  el.attribution(fb, fs)
  ```

**Interview**

- **4.I1** "Why logistic regression and not gradient boosting?"
- **4.I2** "Your coefficients are hand-set. How would you estimate and validate them with real data?"
- **4.I3** "What is the difference between a point-in-time and a through-the-cycle PD?"

---

## 5. Exposure at default (EAD)

**Concepts**

- **EAD**: dollars owed on the day the loan counts as defaulted.
- **Amortisation**: scheduled principal repayments shrink the balance over time.
- **Capitalised arrears**: about three months of unpaid interest, because default means 90+ days.
- **CCF** (credit conversion factor): the share of an undrawn limit assumed drawn by default.
- **Netting**: whether to subtract the offset balance. Here it is not.

**Questions**

- **5.Q1** Why is EAD the least interesting of the three for a mortgage, and the most interesting for a credit card?
- **5.Q2** By hand: balance $540,000, rate 6.2%, undrawn redraw $10,000. What is the EAD?
- **5.Q3** Why is the offset balance not netted? What would change your mind?
- **5.Q4** What does the engine assume about prepayments, and which way does that push losses?

**Code reading**

- **5.R1** Read `SimpleEAD.components` in `stress_engine/lgd_ead.py`. Match each column to a line in your answer to 5.Q2.
- **5.R2** Which quarter's balance does EAD start from? Where was it rolled forward?
- **5.R3** What is `from_config(**overrides)` for?

**Hands-on**

- **5.H1** Predict which change moves the loss more: drawing all of the redraw, or netting offsets.
  ```python
  for kw in ({}, {"redraw_ccf": 1.0}, {"offset_netting": True}):
      s = replace(setup, ead_model=le.SimpleEAD.from_config(**kw))
      print(kw, round(s.run(cfg.presets["SEVERE"]).loan_quarter.el_net.sum() / 1e6, 1))
  ```
- **5.H2** Average the components across the book in quarter 1. What share of EAD is not balance?
  ```python
  q1 = severe.loan_quarter.query("quarter == 1")
  ead.components(q1).sum() / q1.ead.sum()
  ```

**Interview**

- **5.I1** "How would EAD differ if this were a book of credit cards or lines of credit?"

---

## 6. Loss given default (LGD)

**Concepts**

- **LGD**: the share of EAD never recovered.
- **Cure or sale**: most defaults cure at a small cost. Some end in a forced sale.
- **P(sale)**: rises with LVR at default, because equity gives the borrower a way out.
- **The waterfall**: value at sale, less forced-sale discount, less costs, discounted to the default date, compared with EAD.
- **Hockey stick**: zero loss while the sale covers the debt, then almost dollar for dollar.
- **Gross and net**: before and after LMI and the Home Guarantee Scheme.
- **Downturn LGD**: LGD measured under bad conditions, not average ones.
- **Wrong-way risk**: the insurer is weakest exactly when claims are highest.

**Questions**

- **6.Q1** Why use the house price a year after default and not today's?
- **6.Q2** By hand: a townhouse is worth $600,000 at default and prices fall another 10% before the sale. Discount 12%, sale costs 3%. Ignore holding costs and discounting. EAD is $560,000. What are the shortfall and the LGD if sold?
- **6.Q3** Why is the loan's final LGD much lower than your answer to 6.Q2?
- **6.Q4** Why discount the recovery, and at what rate here?
- **6.Q5** PD and LGD both rise when prices fall. What goes wrong if you model them as independent?
- **6.Q6** In SEVERE, a default in quarter 4 sells at the very bottom of prices (quarter 8). Yet the average LGD of defaulters peaks later, around quarter 7 or 8. Why?
- **6.Q7** What does the model assume about prices after the last quarter?

**Code reading**

- **6.R1** In `CollateralLGD.waterfall`, explain the line that builds `value_sale` with `g.shift(-W)`. Why must rows be sorted?
- **6.R2** Where is LMI applied, and where is the Home Guarantee Scheme capped?
- **6.R3** Find `possession` in `lgd_ead_config.json`. Reproduce the 30% at 80% LVR by hand.
- **6.R4** What must a replacement LGD model return? Where is that enforced?

**Hands-on**

- **6.H1** Rebuild the "prices -15%" column in a spreadsheet, then compare every step.
  ```python
  le.teaching_waterfall(ead, lgd).round(3)
  ```
- **6.H2** By hand, using the same loan: how far can prices fall before the first dollar of loss if it is sold? Starting LVR is 75%, so guess before you calculate.
- **6.H3** Look at the curve by LVR. Which two things rise together, and where does net split away from gross?
  ```python
  le.lgd_by_band(severe.loss).round(3)
  ```
- **6.H4** Predict: does a slower workout (8 quarters, not 4) raise or lower the SEVERE loss? Name the forces pulling each way.
  ```python
  slow = replace(setup, lgd_model=le.CollateralLGD.from_config(workout_quarters=8))
  slow.run(cfg.presets["SEVERE"]).loan_quarter.el_net.sum() / 1e6
  ```

**Interview**

- **6.I1** "Why is mortgage LGD so low in normal times, and what makes it jump?"
- **6.I2** "Would you report expected loss gross or net of mortgage insurance?"

---

## 7. Expected loss and attribution

**Concepts**

- **EL = PD x EAD x LGD**, per loan per quarter, then summed.
- **Loss rate**: total EL / performing balance at the start.
- **Concentration**: a segment's share of the loss / its share of the balance. Above 1 means more than its share.
- **Attribution**: how much of a change comes from PD, from EAD and from LGD.
- **Shapley**: average each factor's effect over every order of switching them on. Adds up exactly.
- **Correlation matters**: the product of averages is not the average of products.
- **EL and provisions**: EL here is a stress loss. An accounting provision (AASB 9) adds stages, lifetime losses and probability-weighted scenarios.

**Questions**

- **7.Q1** Write the EL formula for one loan in one quarter. Why does it use `default_in_q` and not `pd_q`?
- **7.Q2** By hand: EAD $100,000. Base PD 1% and LGD 10%. Stressed PD 3% and LGD 20%. Split the change in EL between PD and LGD using Shapley.
- **7.Q3** What is wrong with "PD effect = change in PD x base EAD x base LGD", and so on for each factor?
- **7.Q4** First home buyers hold about a fifth of the balance and around half of the SEVERE loss. Which of PD, EAD and LGD explains that?
- **7.Q5** What is the difference between expected loss, unexpected loss and stress loss?

**Code reading**

- **7.R1** Read `add_expected_loss` in `stress_engine/expected_loss.py`. What is `protection_recovery`, and who pays it?
- **7.R2** In `attribution`, find the Shapley weight. What are the weights for three factors?
- **7.R3** How does `by_segment` cope with a column that is not already in the loan-quarter table?

**Hands-on**

- **7.H1** Break it on purpose: use the wrong PD and see how far out the loss is.
  ```python
  f = severe.loan_quarter
  (f.pd_q * f.ead * f.lgd_net).sum() / 1e6, f.el_net.sum() / 1e6
  ```
- **7.H2** Multiply the averages and compare with the true loss. Where did the rest go?
  ```python
  n = f.loan_id.nunique()
  f.groupby("loan_id").default_in_q.sum().mean() * f.ead.mean() * f.lgd_net.mean() * n / 1e6
  ```
- **7.H3** Predict which LVR band has the highest concentration, then check. Try `suburb_maturity` and `loan_purpose` too.
  ```python
  el.by_segment(severe, "lvr_band_today", book, areas)[["balance_share", "el_share", "concentration", "pd_12q", "lgd_net"]].round(3)
  ```
- **7.H4** Compare the attribution for a price shock and a rate shock. Say which factor should dominate each before you look.
  ```python
  for k in ("HPI_30", "RATE_200"):
      print(k, el.attribution(base, setup.run(cfg.presets[k])).round(3), sep="\n")
  ```

**Interview**

- **7.I1** "Losses rose sharply under stress. Explain why to a non-technical committee."
- **7.I2** "How does this differ from an AASB 9 provision?"

---

## 8. Capital

**Concepts**

- **CET1**: the highest-quality capital, mostly shareholders' equity. First to absorb losses.
- **RWA** (risk-weighted assets): exposure x risk weight. **CET1 ratio** = CET1 / RWA.
- **Two squeezes**: losses shrink the top of the ratio while higher risk weights grow the bottom.
- **IRB formula**: capital for a 1-in-1,000 year loss, minus the loss already expected.
- **One-factor model**: every borrower shares exposure to one economy-wide factor. Asset correlation R says how much.
- **Buffer and minimum**: falling into the buffer restricts payouts. Falling below the minimum is far worse.
- **`pit_weight`**: how far capital PD and LGD follow the scenario. 0 holds today's values, 1 follows fully.
- **Floors and multipliers**: regulator settings that override the model.
- **Payout lock and tax**: the dashboard's rules for profit. The engine leaves them off.

**Questions**

- **8.Q1** Why does the IRB formula subtract PD at the end?
- **8.Q2** Tag each number as anchored to data, calibrated, regulatory or hand-set: cash rate 4.85%; PD intercept; forced-sale discount 10%; R = 0.15; the 1.4 multiplier; `pit_weight` 0.25; starting CET1 11%.
- **8.Q3** Which hurts the ratio first in SEVERE, losses or RWA? Why?
- **8.Q4** Why does capital start from *gross* LGD when the headline loss is *net*?
- **8.Q5** Why does the 10% LGD floor bind for most loans in calm conditions?
- **8.Q6** With profit switched on and everything retained, what happens to the ratio over time? How does the payout rule fix that?
- **8.Q7** Why is there no tax credit in a loss-making quarter?
- **8.Q8** Every scenario starts from the same capital dollars. Where is that fixed?

**Code reading**

- **8.R1** Match each term in `irb_k` (`stress_engine/expected_loss.py`) to the formula in its docstring.
- **8.R2** In `risk_weights`, find where `pit_weight` blends PD and LGD, then where the floors apply. Does the order matter?
- **8.R3** What is `alive`, and why add `default_in_q` back to `survival`?
- **8.R4** In `capital_path`, walk through one quarter with `pay_out_above_start` on. When is a payout locked?

**Hands-on**

- **8.H1** By hand or in Excel (`NORM.S.DIST(x, TRUE)`, `NORM.S.INV`): find K and the final risk weight for PD 1%, LGD 20%, an owner-occupier P&I loan. Check:
  ```python
  k = el.irb_k([0.01], [0.20])[0]
  k, k * 12.5 * 1.4, k * 12.5 * 1.4 * 1.1
  ```
- **8.H2** Double the PD, then double the LGD. Which doubles the risk weight and which does not?
  ```python
  el.irb_teaching_table().round(3)
  ```
- **8.H3** At quarter 4 of SEVERE, work out the ratio twice: with losses but unchanged RWA, then with higher RWA but no losses. Which squeeze was bigger?
  ```python
  c = severe.capital.set_index("quarter")
  c.loc[[0, 4, 8, 12], ["rwa", "cet1", "cet1_ratio"]]
  ```
- **8.H4** How much does one judgement call matter?
  ```python
  el.capital_sensitivity(setup, severe.loss).round(4)
  ```

**Interview**

- **8.I1** "Explain the difference between expected loss and capital."
- **8.I2** "Why did you choose a `pit_weight` of 0.25?"
- **8.I3** "Your CET1 ratio falls faster than your losses explain. Why?"

---

## 9. Challenge and reverse stress testing

**Concepts**

- **Sensitivity**: change one input, watch the output. **Tornado**: rank inputs by effect.
- **Interaction**: when shocks together do more than the sum of each alone.
- **Reverse stress test**: start from failure and search for the scenario that gets there.
- **Bisection**: halve the bracket until the answer is pinned down. Needs a function that moves one way.
- **Breach frontier**: the line across a grid where capital breaks.
- **Validation and sensitivity are different**: ranking assumptions does not prove any of them right.

**Questions**

- **9.Q1** Why run each shock alone when the real scenario has all of them?
- **9.Q2** What makes the shocks compound? Name three separate mechanisms in the code.
- **9.Q3** Why do the PD coefficient flexes re-solve the intercept?
- **9.Q4** Raising every PD by half increases losses a lot but barely hurts the CET1 trough, and can even improve it. How?
- **9.Q5** The reverse stress test keeps SEVERE's shape and changes only its size. What could that miss?
- **9.Q6** What do one-at-a-time flexes miss?

**Code reading**

- **9.R1** In `macro_sensitivity` (`stress_engine/challenge.py`), how is one variable switched on?
- **9.R2** Find the bisection loop in `reverse_stress`. What are the two early exits for?
- **9.R3** `_flexes` returns functions and not results. Why?
- **9.R4** `breach_grid` uses `customise` on SEVERE. What happens to the cash-rate path?

**Hands-on**

- **9.H1** Guess the order of the three single shocks, then the gap between their sum and all together (about 10 seconds).
  ```python
  ch.macro_sensitivity(setup, cfg)[["el_net_$m", "loss_vs_base_$m", "cet1_trough"]].astype(float).round(3)
  ```
- **9.H2** How severe before the buffer goes? Is that scenario plausible? (about 30 seconds)
  ```python
  ch.reverse_stress(setup, cfg).T
  ```
- **9.H3** Test an interaction the tornado misses: double the unemployment coefficient *and* cut the LMI pay-out to 50%, each alone and then together.
  ```python
  c2 = {k: dict(v) for k, v in pd_model.coefficients.items()}
  c2["unemployment_change"]["value"] *= 2
  strong = replace(pd_model, coefficients=c2).calibrate(pdm.today_drivers(book, areas, cfg.anchors), 0.01)
  low_lmi = replace(lgd, lmi_claim_paid_share=0.50)
  loss = lambda p, l: el.Setup.build(book, areas, cfg.anchors, p, ead, l).run(cfg.presets["SEVERE"]).loan_quarter.el_net.sum() / 1e6
  [round(loss(p, l), 1) for p, l in ((pd_model, lgd), (strong, lgd), (pd_model, low_lmi), (strong, low_lmi))]
  ```
- **9.H4** Run the full set from PowerShell and read the tornado: `python stress_engine/challenge.py --skip-grid`

**Interview**

- **9.I1** "What is a reverse stress test and why would a regulator want one?"
- **9.I2** "Which assumption are you least comfortable with, and how much does it matter?"

---

## 10. Monte Carlo (not in the repo)

The engine is deterministic: one path in, one answer out. Monte Carlo was left out on purpose. You
still need it for interviews, and the IRB formula in topic 8 is a Monte Carlo result solved on paper.

**Concepts**

- **Deterministic and stochastic**: one chosen path, or thousands of random ones.
- **Loss distribution**: the result is a spread of outcomes, not a number.
- **VaR and expected shortfall**: the loss at a chosen percentile, and the average loss beyond it.
- **Asset correlation**: defaults cluster because borrowers share one economy. This is what fattens the tail.
- **Convergence**: the answer settles as runs increase. The far tail settles last.
- **Garbage in**: the probabilities are only as good as the distributions you assume.

**Questions**

- **10.Q1** What question can Monte Carlo answer that a stress test cannot, and the reverse?
- **10.Q2** Why is it wrong to draw a confidence band around Baseline on the dashboard?
- **10.Q3** With zero correlation and a huge portfolio, what does the loss distribution look like?
- **10.Q4** What would you need to turn this engine into a Monte Carlo one? List the pieces.

**Hands-on**

- **10.H1** Simulate the one-factor model and compare its 99.9th percentile with the IRB formula. Fill in the missing line yourself: the PD of each borrower *given* the economy `z`. (Hint: it is the inside of `irb_k`, with `z` in place of the fixed 99.9% shock. Watch the sign.)
  ```text
  PD, LGD, R = 0.02, 0.20, 0.15
  z = np.random.default_rng(1).standard_normal(200_000)     # the economy, one draw per simulated year
  pd_given_z = ...                                          # your line
  loss = LGD * pd_given_z
  np.quantile(loss, 0.999), el.irb_k([PD], [LGD])[0] + PD * LGD
  ```
- **10.H2** Change R to 0.05 and 0.30. What moves, the average or the tail?
- **10.H3** A rough probability view: get the loss at four severities, then draw 10,000 severities from a distribution you choose (about 15 seconds). Which matters more to the 99th percentile, the engine or your choice of distribution?
  ```python
  bp, sp = (sc.build_paths(cfg.presets[k], cfg.anchors) for k in ("BASE", "SEVERE"))
  ks = [0.0, 0.5, 1.0, 1.5]
  L = [ch.run_state_paths(setup, sc.blend(bp, sp, k)).loan_quarter.el_net.sum() / 1e6 for k in ks]
  draws = np.abs(np.random.default_rng(1).normal(0, 0.4, 10_000)).clip(max=1.5)
  sim = np.interp(draws, ks, L)
  np.mean(sim), np.quantile(sim, [0.5, 0.95, 0.99])
  ```

**Interview**

- **10.I1** "Why didn't you use Monte Carlo?"
- **10.I2** "How would you add it?"

---

## 11. The dashboard

**Concepts**

- **Streamlit reruns the whole script** on every interaction. Caching is what makes that bearable.
- **`cache_resource` and `cache_data`**: one shared live object, and stored copies of results.
- **Session state**: what survives a rerun, such as which scenario each side has picked.
- **Custom component**: plain HTML and JavaScript that receives data from Python and can send values back.
- **Diverging colour scale**: cream is normal, green better, red worse. What "normal" means is a choice.
- **Dashboard-only assumptions**: five years, 1% profit, 30% tax and the payout lock.

**Questions**

- **11.Q1** The dashboard and the command line give different SEVERE numbers. List every reason.
- **11.Q2** Why lead with the capital low point and not the final ratio?
- **11.Q3** What does "vs rest of SA" show that "vs Baseline" hides, and the reverse?
- **11.Q4** Why does moving a Capital slider respond faster than dragging a curve?

**Code reading**

- **11.R1** In `dashboard/app.py`, follow a scenario from `side_scenario` to `get_result`. Where does the engine run?
- **11.R2** Why does `get_loss` keep only one entry, and what does `get_result` store in its place?
- **11.R3** In `dashboard/curves.py`, what does `to_keypoints` convert, and why does `reshape` return an untouched preset as is?
- **11.R4** In `dashboard/map_view.py`, how does `_scale` choose cream and the two ends? Why use the 97th percentile and not the maximum?
- **11.R5** What does `dashboard/first_run.py` do, and why build in a temporary folder first?

**Hands-on**

- **11.H1** In the [live app](https://synthetic-sa-mortage-scenario-analysis-dnaefhyvxuedgckyidrwma.streamlit.app) (it may need a minute to wake), compare Rate shock with Worst. Write down your prediction for loss, defaults and capital low point first.
- **11.H2** Start from Baseline. Drag only house prices to -35%, note the loss, put them back, then drag only unemployment to 10%. Then do both. Which lesson from topic 9 did you just see?
- **11.H3** Set Profit to 0 in the Capital panel. What happens to the capital low point, and why is this the "clean" number?

**Interview**

- **11.I1** "Give me a two-minute demo." Practise it with the app open.
- **11.I2** "What did you leave off the screen, and why?"

---

## 12. Code patterns and tests

**Concepts**

- **Dataclass, `frozen=True`, `replace`**: small named bundles of settings, and safe copies with one change.
- **Protocol**: "anything with these methods will do". No inheritance needed.
- **Pure function**: same input, same output, nothing changed elsewhere.
- **Vectorised numpy and pandas**: act on whole columns. The only big loop is over quarters.
- **`groupby`, `merge`, `pivot`, `shift`, `cumprod`**: five verbs that explain most of the engine.
- **Fixtures**: shared set-up for tests. **Property test**: check a rule that must always hold, not one number.
- **Seed**: makes random data repeatable.

**Questions**

- **12.Q1** Why build `Setup` once and not on every run?
- **12.Q2** Why does `project_drivers` loop over quarters but never over loans?
- **12.Q3** Why does `scenarios.py` have its own `_round`?
- **12.Q4** The tests run on a made-up grid and not on the real book. What do you gain and lose?

**Code reading**

- **12.R1** Find `PDModel` in `pd_model.py`. How does `run_paths` check that a model fits?
- **12.R2** Read `test_el_is_pd_x_ead_x_lgd` and `test_attribution_adds_up` in `tests/test_expected_loss.py`. What rule does each protect?
- **12.R3** Which test proves the LGD model uses the *later* house price? How does it prove it?
- **12.R4** Explain the `if __package__ in (None, "")` lines near the top of the engine files.

**Hands-on**

- **12.H1** Run one test file, then everything: `python -m pytest -q tests/test_pd_model.py`, then `python -m pytest -q tests`
- **12.H2** Prove the tests work. In `add_expected_loss`, change `f.default_in_q` to `f.pd_q`, run `python -m pytest -q tests/test_expected_loss.py`, see what fails, then undo it with `git restore stress_engine/expected_loss.py`. (Check `git status` first: `git restore` throws away every unsaved change to that file.)
- **12.H3** Write one new test on a scratch branch (`git switch -c practice`): P(sale) must rise with LVR and stay between 0 and 1.
- **12.H4** Use the history as documentation: `git log --oneline -- stress_engine/expected_loss.py`

**Interview**

- **12.I1** "How would another analyst plug their own model into this?"
- **12.I2** "How do you know the code is right?"

---

## 13. Model risk and telling the story

**Concepts**

- **Model risk**: loss from a wrong model, or a right model used wrongly.
- **Validation**: independent checks of concept, data, implementation and outcomes. **Back-testing** compares predictions with what happened.
- **Limitation, assumption, bug**: known and accepted, chosen and arguable, or simply wrong. Keep them apart.
- **Second-round effects**: forced sales push prices down, tighter lending slows the economy.
- **Management actions**: what the bank would do in response, such as repricing or cutting dividends.
- **Static balance sheet**: no new lending and no prepayment.
- **Effective challenge**: someone able and allowed to say "I don't believe this".

**Questions**

- **13.Q1** For each of these gaps, say whether fixing it would raise or lower the SEVERE loss: no prepayment; no feedback from forced sales to prices; flat incomes; no wind-down of savings; no management actions.
- **13.Q2** Which results survive the models being placeholders, and which do not?
- **13.Q3** Which three pieces of real data would you ask for first, and why?
- **13.Q4** What can you say about how likely SEVERE is?

**Code reading**

- **13.R1** Open `docs/LIMITATIONS.md` section 3. It says the job-loss shock "hits income". Check that against `project_drivers` and `LogisticPD.contributions`. Is it true?
- **13.R2** Take five `_why` notes from the config files. For each: is it evidence, convention or judgement?
- **13.R3** After default a loan leaves the risk-weighted assets. Find where. Is that realistic?

**Hands-on**

- **13.H1** Write a half-page committee memo on SEVERE: the answer, what drives it, where it sits, what you do not trust, what you recommend. No formulas.
- **13.H2** Write the validator's reply to your own memo: the five hardest questions you can think of.
- **13.H3** On paper, port the framework to car loans. For each stage, say what stays, what changes and what disappears.

**Interview**

- **13.I1** "What is the biggest weakness of this project?"
- **13.I2** "How did you use AI to build it, and what did you do yourself?"
- **13.I3** "If you had another month, what would you do?"

---

## Capstones

Do these last. Each ties the topics together, and none needs more than a page or a spreadsheet.

- **C1. One loan, by hand.** Rebuild SEVERE quarter 4 for loan `L0006789` in a spreadsheet: rate, repayment, DSR, LVR, PD, EAD, LGD, EL. Start from its row in `book`, its SA2's row in `areas` and the balance at the start of quarter 4. Aim to match the engine to the dollar. If you can do this, you understand the engine.
  ```python
  book.set_index("loan_id").loc["L0006789"]
  areas.set_index("sa2_code").loc[book.set_index("loan_id").loc["L0006789", "sa2_code"]]
  pd_model.intercept
  severe.loan_quarter.query("loan_id == 'L0006789' and quarter == 4").T
  ```
- **C2. A tiny engine from a blank file.** About 40 lines, no copying: 1,000 made-up loans, one stressed quarter, a logistic PD, a simple LGD, EL and a loss rate. Turn Copilot's suggestions off.
- **C3. Mock interview.** 30 minutes, using the interview prompt in [README.md](README.md). Record yourself.
- **C4. Teach it.** Explain the double trigger, conditional PD and the two capital squeezes to someone who does not work in risk.
