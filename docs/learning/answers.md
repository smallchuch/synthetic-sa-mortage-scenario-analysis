# Answer checks

Try the item in [workbook.md](workbook.md) first. These are short on purpose: they give the points a
good answer hits, not a script to memorise. For interview items, build your own wording.

**Which version of the settings do you have?** Engine results depend on the config files. Two sets of
numbers appear below. Look at `lmi_claim_paid_share` in `stress_engine/lgd_ead_config.json`:

| SEVERE, 12 quarters, 50,000 loans | Set A: 0.85 | Set B: 0.66 (recalibrated Worst) |
|---|---|---|
| Net loss | $280m, 1.51% | $243m, 1.31% |
| Loans defaulted | 13.3% | 9.0% |
| Net LGD of defaulters | 9.6% | 12.3% |
| Gross loss absorbed by LMI and the guarantee | 62% | 50% |
| CET1 low point (no profit, no payout) | 3.0% | 4.0% |

Where an answer gives two numbers like "$280m / $243m", they are A / B. If yours match neither, the
settings have moved on: trust your run, and check that the *reason* still holds.

---

## 0. The map of the repo

- **0.Q1** Loan book (`data_generation/generate_sa_mortgages.py`), scenario (`scenarios.py`), drivers and PD (`pd_model.py`), EAD and LGD (`lgd_ead.py`), EL and capital (`expected_loss.py`). Then challenge (`challenge.py`) and dashboard (`dashboard/app.py`).
- **0.Q2** Risk changes every quarter: rates reprice, prices fall, balances amortise. And losses must be added up by quarter, segment and suburb. The finest grain answers all of them with a `groupby`.
- **0.Q3** None of the engine files need to change. You pass a different object with `name` and `predict(drivers)`. PD, EL and capital *results* change. The LGD of each loan does not, though the average LGD of defaulters does, because different loans default.
- **0.Q4** Changes: SEVERE paths, PD, EL, capital and dashboard Worst, plus the scenario tables in SQLite once regenerated. Does not change: the loan book itself, other presets, today's PD calibration, starting capital.
- **0.R1** Check: scenarios turn parameters into paths; PD projects drivers then scores them; LGD/EAD price a default; expected loss combines them and adds capital; challenge attacks the answer.
- **0.R2** `Setup.run` → `scenarios.build_paths` and `to_sa2` → `Setup.run_paths` → `lgd_ead.run_paths` → `pd_model.run_paths` → `project_drivers`. On the way back up: `lgd_ead.attach`, then `Setup.attach` (EL, risk weights, capital path).
- **0.R3** `HORIZON = 20` in `dashboard/app.py`. `get_setup` uses `replace(cfg.anchors, horizon_quarters=HORIZON)`, which makes a copy. The JSON stays at 12.
- **0.H1** See the table above.
- **0.H2** The rate rises to quarter 3 then falls. LVR climbs until quarter 8, passing 100% in quarter 5, and PD jumps there because the double trigger switches on. LGD rises with LVR. After quarter 8, prices and jobs recover, so everything eases. Repayments *fall* late on, yet PD stays high: jobs and equity drive it, not rates.
- **0.I1** Hit: what goes in, what comes out, the chain, that the models are placeholders, one insight (shocks compound), one honest limit.
- **0.I2** Agree on the levels, defend the method. The value is the machinery, the ranking of drivers and the interactions. Every input can be swapped for real data. Say what you would need to trust a number: real defaults and a back-test.

## 1. The loan book

- **1.Q1** A default with enough equity costs almost nothing, because the sale clears the debt. Negative equity with a paying borrower costs nothing either. Loss needs both.
- **1.Q2** Pay: DSR, months of buffer, industry. Covered: LVR, LMI, dwelling type (it sets the forced-sale discount).
- **1.Q3** Little principal repaid, and bought near the 2026 price peak, so LVR is high. Incomes have had little time to grow, so DSR is high too.
- **1.Q4** Variable: at once. Fixed: at expiry, then the full change lands in one jump on top of the move to the revert rate.
- **1.Q5** Incomes that would fail the test are raised to the minimum that passes. That caps the loan relative to income, so few loans have DTI of 6 or more.
- **1.R1** Location, origination date, dwelling and purpose, property value, LVR and balance, loan terms, rates, amortised balance, borrower income, risk metrics, arrears. Location carries price, beta, unemployment and maturity, which shape the rest. Income must be large enough to have passed serviceability for that loan.
- **1.R2** `z = ...` then `1 / (1 + exp(-z))`: the same logistic shape as `LogisticPD`.
- **1.R3** Loans join borrowers on `borrower_id` and properties on `property_id`. Properties join `sa2_areas` on `sa2_code`. The engine reads `v_loan_book`.
- **1.R4** The same book every run, so any change in results comes from the code or the settings.
- **1.H1** Both rise with vintage. Mean LVR goes from about 0.22 (2016) to 0.75 (2026). Negative equity appears only from 2024.
- **1.H2** 0 flags 27,288; 1 flag 14,578; 2 flags 5,411; 3 flags 2,369; 4 flags 354. So 8,134 loans, about 16%, carry two or more.
- **1.H3** Houses about $406k, townhouses $325k, units $276k. Arrears of 30+ days are close to 1.2% in all three: the arrears score does not use dwelling type.
- **1.I1** Recent, high-LVR loans to first home buyers in high-unemployment suburbs. Name the layering, not one factor.
- **1.I2** Compare it with public benchmarks and name the misses yourself: low DTI, one loan per borrower, an unsourced median price, no payment history.

## 2. SA2 geography

- **2.Q1** SA4 averages inner suburbs with growth corridors and hides concentration. Going finer means fewer loans per area, so more noise.
- **2.Q2** Down 42% (35% x 1.2).
- **2.Q3** 10 + (6.0 - 4.7) x 10 / 4.7 = 12.8%. The gap more than doubles from 1.3 to 2.8 points.
- **2.Q4** Real: boundaries, names, nesting, positions. Invented: price levels, betas, unemployment by SA2, maturity, equal dwelling weights.
- **2.Q5** Not a finding about Adelaide. The SA4 anchors and the maturity rule put higher unemployment, a higher beta and younger buyers there. It shows the engine can *find* a concentration that was built in.
- **2.R1** Metro price has a loading of -0.5 on standardised distance to the CBD, plus noise. Unemployment follows price with elasticity -0.6, plus noise.
- **2.R2** The dwelling-weighted SA2 average still equals the SA4 calibration, so SA4 totals stay comparable.
- **2.R3** Measure how much the metric varies across SA2s. Shuffle loans across SA2s many times to see how much variation chance gives. One minus the ratio is the share that is more than noise.
- **2.R4** The centroid of a coastal or crescent-shaped area can fall in the sea or next door. A representative point is always inside.
- **2.H1** The worst are mostly low maturity with high unemployment and beta above 1. A few have under 100 loans (Port Augusta, APY Lands), so read those with care. The worst 20% of SA2s hold about 18% of the balance and about 40% of the loss in set A.
- **2.H2** About 1.05, so a 35% state fall is about a 37% average fall across loans. Betas were calibrated per SA4 and never scaled to average 1 across the book. Fix: divide by the average beta, weighted by property value (about 1.03 on that weighting). Whether you want to depends on whether the state index covers all dwellings or only this book.
- **2.H3** Signal shares are about 98% (average balance), 91% (severe negative equity) and 86% (LVR over 80%). Near 0% would mean the map is mostly noise.
- **2.I1** `build_sa2_areas.py --inputs real.csv`, keyed on `sa2_code`. The `source` column records what was real. Concentration could move a lot. The method would not.
- **2.I2** Describe the shuffle test and the 30-loan minimum. Then add that real signal in synthetic data is still a design choice.

## 3. Scenario design

- **3.Q1** Expected path; plausible bad outcome; tail event. The baseline already has some losses, so the stress effect is the difference.
- **3.Q2** CPI. It keeps the story coherent (it explains the rate path and feeds `check`) and is ready to drive living costs later.
- **3.Q3** A supply shock pushes inflation up, the RBA hikes, then recession forces cuts. Borrowers lose buffer to higher repayments just before jobs go.
- **3.Q4** 4% of the peak shock, not of the current level. A 35% fall recovers 1.4 points a quarter.
- **3.Q5** Unemployment and growth (Okun's law); the RBA's response to inflation and jobs. House prices responding to rates is another.
- **3.Q6** Extreme tests, such as reverse stress tests, are legitimate. The tool flags, the analyst decides.
- **3.R1** `shock`: size of the move. `ramp`: the share reached so far, capped at 1. `recovery`: the share still in place after the peak. `level`: start plus the move, in the variable's units, then floored.
- **3.R2** So nobody can change an official preset by accident. `customise` returns a new `Scenario`.
- **3.R3** They are dropped, so the slider value drives the path. Otherwise the hand-drawn points would silently win.
- **3.R4** Levels: unemployment and CPI. Changes: cash rate (bp) and house prices (fraction).
- **3.H1** Quarter 3: -0.03 x 3/6 = -0.015. Quarter 8: -0.03 x (1 - 0.04 x 2) = -0.0276.
- **3.H2** Yes: unemployment up over 2 points while prices barely fall. It warns and still runs.
- **3.H3** No. Half severity gives about 16% / 19% of the loss. Losses are convex: several terms rise together and some only switch on past a threshold.
- **3.H4** No single answer. Check that the story explains every variable, `sc.check` is clean or you can defend the note, and you compared it with BASE and SEVERE.
- **3.I1** Shape from a story (supply shock, then recession), size checked against the early 1990s and APRA-style tests, coherence checked by rule. Admit the links are judgement.
- **3.I2** Credible but only one draw. Today's debt levels, rates and products differ. Use history as a plausibility check.

## 4. Probability of default (PD)

- **4.Q1** Cash rate → loan rate (now if variable, at expiry if fixed) → repayment → DSR, payment shock and buffer months → log-odds → PD. It also makes principal repay slightly more slowly.
- **4.Q2** Survival 0.99 x 0.98 x 0.97 = 0.9411, so cumulative PD is 5.89%, not 6%. `default_in_q` for quarter 3 is 0.99 x 0.98 x 0.03 = 2.91%.
- **4.Q3** exp(0.6) = 1.82 times. The model is linear in log-odds. PD and odds only match when PD is small. (Set B uses 0.15: exp(0.45) = 1.57.)
- **4.Q4** It has already defaulted, so its PD is 1. It belongs in existing provisions, not in new defaults.
- **4.Q5** Survival compounds: quarterly = 1 - (1 - PD)^(1/4). At 1% the difference is tiny. At 10% it is 2.60% against 2.50%, and it widens from there.
- **4.Q6** Loans are full recourse, so walking away does not clear the debt. People who can pay usually do.
- **4.Q7** It captures repayments growing against a fixed pot of savings. It misses the pot shrinking: `liquid` is set once and never drawn down, so buffers are too generous late in a stress.
- **4.R1** `fixed_now` turns false once the expiry month has passed. The rate becomes `revert_variable_rate` plus the change in the cash rate.
- **4.R2** It switches to principal and interest over the *remaining* term, so the repayment jumps.
- **4.R3** Never negative: serviceability, payment shock, thin equity, negative equity (all use `maximum(..., 0)`), and with these settings double trigger, employment, arrears, hardship and recent first home buyer. Can be negative: intercept, buffer, credit score and unemployment (if local unemployment falls).
- **4.R4** It halves a bracket from -15 to 5 until the book's average 12-month PD hits 1%. Safe because PD always rises with the intercept, so there is one answer.
- **4.R5** `survival` = running product of (1 - `pd_q`). `default_in_q` = last quarter's survival x `pd_q`. `cum_pd` = 1 - `survival`.
- **4.H1** $3,221.51, $3,533.90, $3,859.08. Up 9.7%, then up 19.8% from the start.
- **4.H2** Set A: 1.63 x 1.67 x 1.93 x 1.83 = 9.6, but together it is 18.4. The double trigger adds another x2.0. Not exactly 2.0 x 9.6, because both the rate shock and the buyer shock shrink the buffer, and together it can only be set once. Set B: product 8.2, together 11.0, trigger x1.4.
- **4.H3** Unemployment rises most, then double trigger and thin equity, about level, then negative equity. In set B the unemployment and double trigger terms are smaller, so the trigger drops to last of the four. Serviceability falls, because rates are cut.
- **4.H4** PD effect is exactly zero. Losses still rise about 4.7 times, all through LGD, but reach only $31m / $39m against $280m / $243m. Most of the stress loss needs PD and LGD to move together, on the same loans.
- **4.I1** You must explain every move, extrapolate sensibly beyond the data and satisfy a validator. Trees rank well but go flat outside the range they were trained on. Fair to add: use one as a challenger model.
- **4.I2** Long panel with at least one downturn, macro variables through loan drivers, out-of-time testing, Gini for ranking, predicted against actual by segment and quarter, and signs that make sense.
- **4.I3** Point-in-time moves with the economy: right for stress losses and provisions. Through-the-cycle is a long-run average: right for stable capital. Real IRB systems sit between.

## 5. Exposure at default (EAD)

- **5.Q1** A mortgage is fully drawn, so EAD is close to balance. A card borrower can draw a large unused limit on the way to default.
- **5.Q2** 540,000 + 540,000 x 0.062/12 x 3 + 0.75 x 10,000 = 540,000 + 8,370 + 7,500 = $555,870.
- **5.Q3** A struggling borrower spends it first. A legal right of set-off, plus evidence that balances are still there at default, would change that.
- **5.Q4** None happen. Balances stay higher than in life, so losses are pushed up.
- **5.R1** `scheduled_balance`, `capitalised_arrears`, `redraw_drawn`, with `offset_netted` at zero.
- **5.R2** The start of the default quarter. It was rolled forward at the bottom of the loop in `project_drivers`.
- **5.R3** It loads the JSON settings and lets you change some for one run, without editing the file.
- **5.H1** Netting offsets matters far more: about -$36m / -$29m, against +$2m for drawing all the redraw. Netting cuts EAD, and because LVR at default uses EAD, it lowers P(sale) as well.
- **5.H2** About 3%: 1.7% capitalised interest and 1.3% redraw.
- **5.I1** CCF on the undrawn limit becomes the main modelling job. Utilisation rises before default. There is no collateral, so LGD is high and flat.

## 6. Loss given default (LGD)

- **6.Q1** The money arrives when the property sells. Today's price ignores the fall still to come.
- **6.Q2** Sale value 540,000; after discount 475,200; after costs 460,944. Shortfall $99,056. LGD if sold 17.7%.
- **6.Q3** Only some defaults end in a sale. The rest cure at a 1% loss, and the final LGD is the weighted average.
- **6.Q4** Money a year later is worth less, and the loan was earning nothing. At the loan's own stressed rate, plus a premium that is 0 here.
- **6.Q5** You understate the tail. The same loans default *and* lose more, at the same time. See 7.H2.
- **6.Q6** Two forces. The sale price is worst for defaults in quarter 4. But P(sale) uses LVR *at default*, which keeps climbing until prices bottom in quarter 8. The second force wins for a few more quarters.
- **6.Q7** Flat at the last quarter's level. In a 12-quarter run, defaults from quarter 9 on sell at the quarter 12 price, so any recovery after that is ignored.
- **6.R1** `shift(-W)` brings the property value from W rows later in the same loan. If rows are not in loan and quarter order, "W rows later" is not "W quarters later". Loans that run out of rows use their last value.
- **6.R2** LMI: `lmi_claim_paid_share` x shortfall, for insured loans. The guarantee: the smaller of the shortfall and the part of the original loan above 80% LVR, capped at 15% of the original value.
- **6.R3** z = -0.85 + 6 x (0.80 - 0.80) = -0.85, and 1/(1 + exp(0.85)) = 29.9%.
- **6.R4** A DataFrame with at least `lgd_gross` and `lgd_net`. `attach` raises an error if either is missing.
- **6.H1** 612,000 → 550,800 → 522,036 → 491,559 → shortfall 64,311 → 11.6% if sold → x 26.5% P(sale), plus 73.5% x 1% → 3.8%.
- **6.H2** Only about 3.9%. Solve V x (0.90 x 0.97 - 0.02) / 1.062 = 555,870, so V = $692,068 against $720,000. The discount, costs and discounting eat almost all of the 25% equity.
- **6.H3** P(sale) and loss if sold both rise with LVR, so LGD curves up. Net splits away above 80%, where LMI and the guarantee start.
- **6.H4** Raises it: $280m to $321m / $243m to $277m. More holding cost, a year more discounting, and early defaults now sell at the bottom. Pulling the other way, defaults near the trough get a longer recovery.
- **6.I1** Most cure, and equity absorbs the rest. It jumps once prices fall past the equity left after costs, and then falls almost dollar for dollar.
- **6.I2** Show both. Net is what the lender loses if insurers pay. Gross shows how much depends on insurers who are hit by the same event.

## 7. Expected loss and attribution

- **7.Q1** EL = `default_in_q` x EAD x LGD. `pd_q` is conditional on having survived, so adding it up counts loans that have already defaulted.
- **7.Q2** Base EL $100, stressed $600, change $500. PD first adds 200, PD second adds 400: average $300. LGD first adds 100, second adds 300: average $200. Total $500.
- **7.Q3** Switching one at a time from base gives 200 + 100 = 300, not 500. The interaction of 200 is missing. Taking them in order adds up but depends on the order you chose.
- **7.Q4** Both PD (about twice as high) and LGD (nearly twice as high). Not EAD. They multiply, so the loss rate is roughly 3.5 times that of other borrowers.
- **7.Q5** Expected: the average you plan for. Unexpected: how much worse than average a bad year can be. Stress: the expected loss *given* one chosen bad story.
- **7.R1** Gross loss minus net loss. Paid by LMI insurers and by the Commonwealth under the guarantee.
- **7.R2** |S|! (n - |S| - 1)! / n!. For three factors: 1/3 when going first, 1/6 for each of the two middle cases, 1/3 when going last.
- **7.R3** It builds segment labels with `_segment_columns` and merges them on `loan_id`. That is why it needs `book` and `areas`.
- **7.H1** $417m / $309m against the true $280m / $243m. It double counts.
- **7.H2** Only about $114m / $94m. The missing part is correlation: the loans and quarters with high PD also have high LGD. This is why banks model loan by loan.
- **7.H3** 90%+ at about 3.1 / 3.7. Its net LGD is held down by insurance, so its PD does most of the work. Under 60% holds 44% of the balance and about 2% of the loss.
- **7.H4** Price shock: mostly LGD (about 57-60%). Rate shock: mostly PD (about 60%). LGD still matters in the rate shock because RATE_200 also has prices down 10%, and the loans that default are high LVR.
- **7.I1** More people cannot pay, and each default costs more because homes sell for less. About half each. Name where it sits. Skip the word Shapley unless asked.
- **7.I2** A provision has stages (12-month or lifetime), discounting, several probability-weighted scenarios and an accounting date. This is one scenario, undiscounted, loss as it occurs.

## 8. Capital

- **8.Q1** The bracket is PD in a 1-in-1,000 year. Subtracting PD removes the loss already expected, which pricing and provisions should cover. Capital is for the unexpected part.
- **8.Q2** Anchored: cash rate. Calibrated: PD intercept. Regulatory: R and 1.4. Hand-set: forced-sale discount, `pit_weight` and starting CET1 (informed by what banks report, but still a choice).
- **8.Q3** RWA. By quarter 4 losses have used about 9% / 8% of capital, but RWA is up about 40% / 29%. Losses take over later.
- **8.Q4** The rules do not let the bank count LMI claims. Insured loans above 80% LVR get a 20% cut to LGD.
- **8.Q5** Model LGD is only a few per cent in calm times, because most defaults cure and equity covers the rest. The floor stops good years from understating risk.
- **8.Q6** It drifts up for ever, which no bank allows. The payout rule releases capital above the starting ratio, but not during a stress or for four quarters after.
- **8.Q7** The credit would be a deferred tax asset, which APRA deducts from CET1. The loss is carried forward instead.
- **8.Q8** `Setup.build` computes `starting_rwa` once, with `pit_weight` 0 on today's book. `capital_path` multiplies it by the starting ratio.
- **8.R1** `g` is G(PD); `stressed` is N(...); the return line is LGD x (stressed - PD).
- **8.R2** Blend first, then the LMI cut, then the floor. Yes, order matters: with the floor last, the LMI cut can never take LGD below 10%.
- **8.R3** The share of the loan performing at the *start* of the quarter. `survival` is measured at the end, so this quarter's defaults are added back.
- **8.R4** Add after-tax profit less losses, compare with the starting ratio x RWA, and pay out any excess. Locked if the quarter made an after-tax loss, or if the ratio was below the start now or in the last four quarters.
- **8.H1** G(0.01) = -2.326, G(0.999) = 3.090. Inside N: (-2.326 + 0.3873 x 3.090) / 0.9220 = -1.225. N = 11.0%. K = 0.20 x (0.1103 - 0.01) = 2.01%. Risk weight 35.1%, or 38.6% after the 1.1 scaling.
- **8.H2** Doubling LGD doubles it exactly (K is proportional to LGD). Doubling PD from 1% to 2% raises it only about 1.56 times.
- **8.H3** Set A: losses only gives 377 / 3,750 = 10.0%. RWA only gives 413 / 5,253 = 7.9%. Actual 7.2%. Higher RWA was the bigger squeeze by far. By quarter 12 it is mostly losses.
- **8.H4** With no profit the low point runs from 4.7% to 1.3% in set A (5.5% to 1.6% in B) as `pit_weight` goes from 0 to 1. Never quote the ratio without saying which setting.
- **8.I1** Expected loss is a cost of doing business, covered by pricing and provisions. Capital is for how much worse than expected it can get.
- **8.I2** Say it is a judgement. Australian ratings sit nearer through-the-cycle but still migrate. Then show the range, because the result is sensitive to it.
- **8.I3** The bottom of the ratio grows as borrowers look riskier. Give the quarter 4 split from 8.H3.

## 9. Challenge and reverse stress testing

- **9.Q1** To learn which one drives the loss, and how much comes only from the combination.
- **9.Q2** Log-odds terms multiply the odds; the double trigger switches on only with strain and negative equity together; EL multiplies a higher PD by a higher LGD.
- **9.Q3** So today's PD stays at 1% and only the *response* to stress changes. Otherwise you would mix up level and sensitivity.
- **9.Q4** Starting capital is 11% of starting RWA. A higher PD raises starting RWA, so the bank starts with more dollars. The change is about +0.3 points in set A and roughly zero in B. Always report dollars beside the ratio.
- **9.Q5** Other stories could break capital sooner or more plausibly: a long rate shock, or prices alone. The breach grid covers some of that.
- **9.Q6** Interactions between assumptions. See 9.H3.
- **9.R1** Copy the BASE paths and overwrite one column with SEVERE's.
- **9.R2** Already breached at the low end, or never breached even at the high end. In either case there is no crossing to search for.
- **9.R3** So each modified `Setup` is built only when its turn comes.
- **9.R4** Unchanged. Only unemployment and prices are customised, so the cash rate keeps its keypoints: up, then cut.
- **9.H1** Prices, then unemployment, then the cash rate. All together adds about 3.5 / 2.5 times the sum of the singles.
- **9.H2** Buffer at about 0.41 / 0.48 of SEVERE: unemployment 7.0% / 7.4%, prices -16% / -18%. That is a plausible recession. The defence: this run assumes no profit at all.
- **9.H3** Set A: 280 → 502 (coefficient), 453 (LMI), 787 (both). The two alone add 396 and together add 508, so they compound. Set B: 243 → 441, 295, 531, so 250 against 288.
- **9.H4** Largest moves: profit, unemployment sensitivity and negative-equity terms. Read `why` in `_flexes` for the story behind each.
- **9.I1** It starts from failure and asks what gets you there. It stops you picking a comfortable scenario, and it gives management a concrete trigger to watch.
- **9.I2** Unemployment sensitivity: large effect, least evidence. Quote the tornado, then say what data would settle it.

## 10. Monte Carlo (not in the repo)

- **10.Q1** Monte Carlo: how likely is a loss this big? Stress test: what happens in this specific story, and why? A story is easier to challenge and act on.
- **10.Q2** A band claims a probability. Nothing in the engine assigns one. Best and Worst are stories, not percentiles.
- **10.Q3** A spike at the expected loss. Independent defaults average out. Correlation is what creates a tail.
- **10.Q4** A generator of correlated macro paths (volatility, correlation, persistence), a faster engine or a proxy for it, a way to run thousands of paths, convergence checks, and percentiles read from the results.
- **10.H1** The missing line is below. It is a minus sign because a *low* z is a bad economy. The two numbers should agree closely: about 3.65% simulated against 3.53% from the formula, a gap that is just sampling error in the far tail.
  ```python
  import math
  PD, LGD, R = 0.02, 0.20, 0.15
  z = np.random.default_rng(1).standard_normal(200_000)
  pd_given_z = el._cdf((el._N.inv_cdf(PD) - math.sqrt(R) * z) / math.sqrt(1 - R)).astype(float)
  loss = LGD * pd_given_z
  np.quantile(loss, 0.999), el.irb_k([PD], [LGD])[0] + PD * LGD
  ```
- **10.H2** The average stays at PD x LGD = 0.40%. The 99.9th percentile moves from about 1.6% (R 0.05) to about 6.7% (R 0.30).
- **10.H3** Mean about $50m / $48m, median $28m / $29m, 99th percentile about $362m / $320m. Now change the 0.4 to 0.2 or 0.6: the 99th percentile moves enormously. The assumed distribution decides the answer, which is the honest objection to a quick Monte Carlo.
- **10.I1** A choice of scope. The committee question is "what happens if", and probabilities need a calibrated macro model that this project does not have.
- **10.I2** Use 10.Q4, and mention that `run_paths` already accepts any set of paths.

## 11. The dashboard

- **11.Q1** 20 quarters against 12; 1% profit against 0; 30% tax against 0; payouts on against off. The PD, EAD and LGD settings are the same.
- **11.Q2** The payout rule brings the ratio back to the start by the end in every scenario, so the end tells you nothing.
- **11.Q3** "vs rest of SA" shows where stress lands within one scenario, even a mild one. "vs Baseline" shows how big it is.
- **11.Q4** Capital settings reuse the cached loan-level loss and redo only the capital arithmetic. A new curve reruns PD, EAD and LGD.
- **11.R1** `side_scenario` → `sj` (to JSON, used as the cache key) → `get_result` → `get_loss` → `setup.run_paths`. The engine runs in `get_loss`, on a cache miss.
- **11.R2** One scenario's loan-level tables take about 1 GB. `get_result` stores a slim version: map frames, the quarterly summary and the capital path.
- **11.R3** Screen units (percent) to engine units (bp change, fraction, level). Returning the preset itself means the same cache key, so there is no needless rerun.
- **11.R4** Cream is the median SA2 under Baseline at that quarter (break-even for P&L). The ends are the 97th percentile of good and bad deviations, so one extreme suburb cannot wash out the rest.
- **11.R5** Builds the book when it is missing. Building in a temporary folder and moving it at the end means an interrupted build never leaves a half-written database.
- **11.H1** Compare your prediction with the screen. The reason to look for: in Rate shock jobs mostly hold up, so PD rises through repayments and LGD rises less.
- **11.H2** The two single changes add up to far less than both together: the shocks compound.
- **11.H3** It falls. With no margin to absorb losses you see credit loss alone, which isolates what the stress itself costs.
- **11.I1** Order that works: the question, the map under Worst, the capital low point, one dragged curve, one honest limit.
- **11.I2** Confidence bands (no probabilities behind them) and the reverse stress test (kept on the command line).

## 12. Code patterns and tests

- **12.Q1** It holds what no scenario changes: PD today, LGD today, starting RWA. It is faster, and it guarantees every scenario starts from the same capital.
- **12.Q2** Each quarter's balance depends on the last, so quarters must go in order. Loans are independent, so numpy handles them all at once.
- **12.Q3** Python and numpy can round a halfway value differently. Python's matches the original tables exactly.
- **12.Q4** Gain: fast, offline, independent of data. Lose: problems that only appear at full scale or in the real geography.
- **12.R1** `isinstance(model, PDModel)`, which works because the protocol is `runtime_checkable`. It checks that `name` and `predict` exist, not that the output makes sense.
- **12.R2** The first: EL is the product, net never exceeds gross, and a loan defaults at most once. The second: the PD, EAD and LGD effects add up to the total change.
- **12.R3** `test_sale_uses_later_quarter_value` in `tests/test_lgd_ead.py`: the sale value in quarter 1 equals the property value in quarter 5, and quarter 12 holds its own value.
- **12.R4** Run as a script, Python does not know about the `stress_engine` package, so the file adds the repo root to the path. When imported normally it does nothing.
- **12.H1** Everything should pass, in well under a minute.
- **12.H2** `test_el_is_pd_x_ead_x_lgd` and `test_attribution_adds_up` fail. If nothing had failed, the test would be worthless.
- **12.H3** One way, saved as `tests/test_practice.py`:
  ```python
  import os, sys
  import numpy as np
  sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
  from stress_engine import lgd_ead as le

  def test_p_sale_rises_with_lvr_and_is_a_probability():
      p = le.CollateralLGD.from_config().p_sale(np.linspace(0, 2, 50))
      assert (np.diff(p) > 0).all()
      assert ((p > 0) & (p < 1)).all()
  ```
- **12.H4** Commit messages say why a line changed, which the code cannot.
- **12.I1** Write an object with `name` and `predict(drivers)`, or wrap a function in `FunctionPD`, with `horizon="annual"` if it gives 12-month PDs. Pass it to `Setup.build`.
- **12.I2** Rules tested in code, one loan rebuilt by hand (C1), known values for the IRB formula, and sensible ordering of scenarios. Right code is not the same as a right model.

## 13. Model risk and telling the story

- **13.Q1** Prepayment: lower, as balances shrink (though the best borrowers leave first). Price feedback: higher. Wage growth: lower, but modelling lost incomes directly would push it up. Savings run-down: higher. Management actions: a smaller fall in capital, less effect on credit loss.
- **13.Q2** Survive, mostly: the direction of effects, shocks compounding, the mechanics, which assumptions matter in *this* set-up. Do not survive: dollar losses, the CET1 level, which suburb is worst.
- **13.Q3** Monthly loan performance through a downturn (PD), workout and sale outcomes (LGD), and real SA2 prices, unemployment and dwelling counts. In that order, because the PD response matters most and has the least evidence.
- **13.Q4** Nothing numerical. You can compare it with history and regulators' tests, and say it is severe but plausible.
- **13.R1** Not literally. `income` never changes in `project_drivers`, so DSR never reflects a lost job. The unemployment shock enters the PD score directly, as its own term. The document describes the intent loosely. The code is the truth, and spotting that is exactly what a validator does.
- **13.R2** Expect mostly judgement, some convention (30% stress line, 90 days) and little evidence. Being able to say which is which is the point.
- **13.R3** `risk_weights`: `alive` leaves out loans that defaulted in earlier quarters. Real defaulted loans stay in RWA until worked out, so late-stress RWA is understated.
- **13.H1** Check: is the answer in the first sentence? Would someone outside risk understand it? Did you say what you do not trust?
- **13.H2** Strong ones: why this severity, what evidence supports the unemployment coefficient, what if insurers do not pay, why no price feedback, what is `pit_weight` hiding?
- **13.H3** Stays: scenario engine, chaining, EL, attribution, challenge, dashboard pattern. Changes: PD drivers, LGD from depreciating vehicles sold in weeks, a different capital formula. Disappears: LMI, offset, redraw, interest-only, house-price betas.
- **13.I1** Pick one and own it: the PD response to unemployment is hand-set and drives the answer. Then say how you measured its effect and what data would fix it.
- **13.I2** Say plainly that you built it with AI assistance and that much of the code was AI-written. Then say what was yours: direction, scope, modelling choices, review. Show you own it by rebuilding one loan by hand (C1) or explaining a function live.
- **13.I3** Name one thing and why it comes first. Estimating PD on real data beats adding features.

## Capstones

- **C1** Quarter 4 of SEVERE for `L0006789`, which is variable, principal and interest, uninsured:
  1. Rate = 6.50 + (5.49 - 4.85) = 7.14%.
  2. Balance at the start of the quarter $478,398.32, with 358 - 9 = 349 months left. Repayment $3,257.34.
  3. DSR = 3,257.34 x 12 / 110,200 = 0.3547. Payment shock = 3,257.34 / 3,051.37 - 1 = 0.0675.
  4. SA2 price change = -0.175 x 1.172 = -0.2051. Property $503,966.60. LVR 0.9493.
  5. SA2 unemployment = 7.35 + (6.69 - 4.70) x 7.35 / 4.70 = 10.46. Rise 3.77, x 0.9 sensitivity = 3.393.
  6. Buffer = (416.31 + 10,000) / 3,257.34 = 3.198 months.
  7. Score the log-odds with `pd_config.json` and the intercept (-5.7875). `pd_q` = 0.643% (A) or 0.544% (B).
  8. EAD = 478,398.32 x (1 + 0.0714 / 4) + 0.75 x 416.31 = $487,249.96.
  9. Sale value in quarter 8 = 634,000 x (1 - 0.4102) = $373,933.20. Recovery $297,708.62. Shortfall $189,541.34. P(sale) 0.5377. LGD 21.38%.
  10. EL = survival to the end of quarter 3 (0.9876 in A) x `pd_q` x EAD x LGD = $661.92 (A) or $560.25 (B).
- **C2** Yours works if PD stays between 0 and 1, EL rises when you worsen any shock, and one loan checks out by hand.
- **C3** Score yourself on three things: did the answer come first, did you say "I don't know" when true, did you volunteer a limit.
- **C4** They should be able to tell you why a job loss *or* a price fall alone does little damage, and both together do a lot.
