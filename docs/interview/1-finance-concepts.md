# The finance behind the project

Each section has the same parts: the idea, a number, why the project does it that way, and what an
interviewer may ask. Say the answers in your own words. A memorised answer falls over at the first follow-up.

**Contents:** [1 The whole idea](#1-the-whole-idea) · [2 The mortgage](#2-how-a-mortgage-works) ·
[3 Risk drivers](#3-what-makes-a-loan-risky) · [4 Scenarios](#4-scenario-design) · [5 PD](#5-probability-of-default-pd) ·
[6 EAD](#6-exposure-at-default-ead) · [7 LGD](#7-loss-given-default-lgd) · [8 Insurance](#8-lmi-and-the-home-guarantee-scheme) ·
[9 Expected loss](#9-expected-loss) · [10 Capital](#10-capital-and-the-cet1-ratio) · [11 Results](#11-reading-the-results) ·
[12 Challenge](#12-challenging-the-result) · [13 Limits](#13-limits-say-these-first) ·
[14 Neighbouring ideas](#14-neighbouring-ideas-you-may-be-asked-about) · [Hard questions](#the-hard-questions) · [Glossary](#glossary)

---

## 1. The whole idea

A stress test asks: **if the economy went badly wrong in this particular way, how much would we lose, and
could we absorb it?**

The chain:

1. **Scenario.** Rates, house prices and unemployment follow a bad path.
2. **Borrowers.** Repayments rise, homes lose value, some people lose jobs.
3. **PD.** The chance each borrower stops paying.
4. **EAD.** How much they owe when they stop.
5. **LGD.** The share of that the lender does not get back.
6. **Expected loss** = PD x EAD x LGD.
7. **Capital.** Losses shrink the lender's own money, while riskier loans need more of it behind them.

**One loan.** Chance of default 0.765%, owed $557,220, share lost 24.4%.
Expected loss = 0.00765 x 557,220 x 0.244 = **$1,041** for that quarter. Do this for every loan and every
quarter, add it up, and you have the project.

**Q. Walk me through your project in 60 seconds.**
"I built a mortgage stress test on 50,000 made-up South Australian home loans. You choose a path for interest
rates, house prices and unemployment. The model works out, loan by loan and quarter by quarter, who might
default, how much they would owe and how much the lender would lose after selling the home. It adds that up,
shows it by suburb, and tracks what it does to capital. The main finding is that shocks compound: job losses
and falling prices together cost far more than the two added up. The data is made up and the model settings are
mostly judgement, so I use it to show the method and the reasoning, not to forecast."

---

## 2. How a mortgage works

- **Principal and interest (P&I):** each repayment covers the interest and pays off some of the loan. Early on
  it is nearly all interest.
- **Interest-only (IO):** nothing is paid off for a few years. Then the loan must be repaid over fewer years, so
  the repayment jumps.
- **Variable and fixed:** a variable rate moves with the market now. A fixed rate holds, then moves all at once
  when the fixed period ends (the "fixed-rate cliff").
- **Offset:** savings that reduce the interest charged. **Redraw:** extra repayments the borrower can take back.
- **Owner-occupier and investor:** living in it, or renting it out.

**Number.** $540,000 over 27 years at 6.2% costs $3,437 a month. At 7.2% it costs $3,785, which is 10% more.
In Excel: `=PMT(6.2%/12, 324, -540000)`.

**Why this choice.** The project recalculates each loan's repayment every quarter, because the timing matters.
A variable borrower feels a rate rise now. A fixed borrower feels it later, in one jump.

**Q. Who is hurt first when rates rise?**
"Variable borrowers with high repayments compared with income and little saved. Fixed borrowers are next, when
their term ends. In this book most loans are variable, so the effect is quick."

---

## 3. What makes a loan risky

A lender loses money only if **two** things go wrong: the borrower cannot pay, **and** the home does not cover
the debt.

| Can they pay? | Is the debt covered? |
|---|---|
| **DSR** (debt service ratio): yearly repayments / gross income | **LVR** (loan-to-value ratio): balance / property value |
| **DTI** (debt-to-income): total debt / yearly income | **Negative equity**: LVR above 100% |
| Savings, in months of repayments | Mortgage insurance |
| Job type, credit score, already behind | Type of home (units are harder to sell) |

**Number.** A $540,000 loan on a $720,000 home has an LVR of 75%. If prices fall 30%, the home is worth
$504,000 and the LVR is 107%.

**Risk layering** means one loan carries several of these at once. New first home buyers often do: a high LVR,
high repayments and little saved.

**In this project.** First home buyers hold 21% of the balance but take 47% of the SEVERE loss. Loans with an LVR
of 90% or more today hold 13% of the balance and take 48% of the loss. Loans under 60% hold 44% and take 2%.
These patterns were partly designed into the data.

**Q. Which loans would you worry about?**
"Recent, high-LVR loans to borrowers with stretched repayments, in areas where jobs are weak. It is the
combination that matters, not one ratio."

**Q. What is the serviceability buffer?**
"Lenders must check a borrower could still pay at a rate at least 3 percentage points above the actual one.
It is APRA's rule. It gives borrowers room before a rate rise causes trouble." APRA also limits how much new
lending can be at six or more times income (20% of new lending, counted separately for owner-occupiers and
investors).

---

## 4. Scenario design

A scenario is a **story** turned into numbers, quarter by quarter. A good one is:

- **Severe but plausible:** bad enough to teach you something, believable enough to act on.
- **Coherent:** the parts fit together. Unemployment doubling while house prices boom would need explaining.
- **Dated:** how fast it hits and how long it lasts matter as much as how deep it goes.

**The Worst (SEVERE) story.** Inflation flares, so the Reserve Bank raises rates by 1 point. That tips the economy
into recession. Unemployment rises from 4.7% to 10% and house prices fall 35% over two years. The Reserve Bank then
cuts rates. Recovery is slow.

| Scenario | Cash rate | House prices | Unemployment |
|---|---|---|---|
| Baseline | -0.5 points | -3%, then recover | 5.0% |
| Rates +200bp | +2 points | -10% | 5.6% |
| House prices -30% | no change | -30% | 6.0% |
| SEVERE | +1, then -1.5 points | -35% | 10.0% |

"bp" is basis points. 100bp is 1 percentage point.

**Why this choice.** The size matches APRA's 2023 industry stress test: unemployment 10%, prices down 35%. Using a
published size means nobody can say it was picked to look good. The shape is a ramp to a peak and then a partial
recovery, because it takes few numbers and anyone can challenge each one.

**Local spread.** Each suburb area has a price sensitivity (beta). With a beta of 1.2, a 35% state fall is a 42%
fall there. Suburbs with high unemployment now rise further than the state.

**Q. How did you choose the scenario?**
"I started with a story, a supply shock followed by a recession. I set the size from APRA's published test. Then I
checked the pieces fit together."

**Q. How likely is it?**
"I cannot say. It is a what-if, not a forecast. A probability would need a model of how these variables move
together, and I did not build one."

**Q. Why not just replay the early 1990s?**
"It is a useful check, but household debt is far higher now, and interest rates were much higher then. I use history to
test whether the numbers are believable, not as the scenario."

**Limit.** The links between rates, prices and jobs are judgement, not an economic model.

---

## 5. Probability of default (PD)

**Default** here means 90 or more days behind. **PD** is the chance of that happening in a period.

**How the model works.** It is a scorecard. Each risk adds points to a total, and the total becomes a probability.
The formula is called **logistic**:

- total (log-odds) = starting point + points for each risk
- PD = 1 / (1 + EXP(-total))

It always gives a number between 0 and 1. Adding points **multiplies the odds**, so risks compound.

**Number.** The borrower on the Practice tab, in a bad quarter:

| Piece | Points | Why |
|---|---|---|
| Starting point | -5.787 | Set so the whole book averages 1% a year today |
| Repayments / income of 30.3% | +0.017 | Only the part above 30% counts |
| Repayment up 10% | +0.101 | |
| Unemployment up 4 points | +0.660 | 0.15 x 4 x job sensitivity 1.1 |
| LVR 107% | +0.514 | Thin, then negative, equity |
| Double trigger | +0.350 | Negative equity and a job shock together |
| About 9 months of savings | -0.690 | Savings protect |
| **Total** | **-4.835** | **PD = 0.79% this quarter**, about 3.1% a year |

**The double trigger.** Someone who loses their job but has equity can sell. Someone with negative equity who
still has a job keeps paying. Trouble comes when both happen.

**Survival.** A loan can default only once. If the chance is 1%, 2% and 3% over three quarters, the total is not 6%.
It is 1 - (0.99 x 0.98 x 0.97) = 5.89%. The chance of defaulting *in* a quarter is the chance of having survived
so far, times that quarter's PD.

**Why this choice.** Logistic models are standard in credit because you can explain every point to a regulator.
The points are hand-set because there is no real default data. The starting point is **calibrated**: solved so the
average is 1% a year today. The jobs setting was then **benchmarked**, so that the worst calendar year in Worst has about
3.9% of loans defaulting, near the 3.6% in APRA's 2003 test.

**Q. Where did your coefficients come from?**
"They are judgement, each with a written reason. I checked the overall result against published Australian stress
tests. With real data I would estimate them on a history that includes a downturn, and test them on a period the
model had not seen."

**Q. Calibrated or estimated: what is the difference?**
"Estimated means fitted to data. Calibrated means adjusted so the output matches a target. My level is calibrated and
my sensitivities are judgement. Nothing is estimated."

**Q. Point-in-time or through-the-cycle?**
"Point-in-time PD moves with the economy, so it suits stress losses. Through-the-cycle PD is a long-run average that
barely moves, so it suits stable capital. I use point-in-time for loss, and a blend for capital."

**Q. Why not machine learning?**
"It may rank borrowers better, but it is harder to explain, and many of these models do not extrapolate well past what
they were trained on. A stress test is about conditions you have rarely seen."

**Limit.** Incomes do not change in the model. Job loss works through the PD points, not through a lower income.
Savings are not run down over time either.

---

## 6. Exposure at default (EAD)

**What is owed when the borrower defaults.** It is more than today's balance.

EAD = balance + about 3 months of missed interest + 75% of any redraw not yet used

**Number.** 540,000 + 540,000 x 7.2%/12 x 3 + 0.75 x 10,000 = 540,000 + 9,720 + 7,500 = **$557,220**.

**Why this choice.** Default is 90 days late, so three months of interest is owed. People in trouble use the
money they can reach first, so most redraw is gone by then. The 75% is a **credit conversion factor (CCF)**. Offset
savings are not subtracted, because a struggling borrower will probably have spent them.

**Q. Why does EAD barely matter here?**
"Mortgages are almost fully drawn. EAD is only about 2 to 3% above the balance. On credit cards it would matter a lot,
because people draw their unused limit on the way to default."

**Limit.** Nobody refinances or pays off early in the model, so balances stay a little higher than in life.

---

## 7. Loss given default (LGD)

**The share of EAD the lender never gets back.**

Most people who fall 90 days behind do not end in a forced sale. They catch up, refinance or sell the home
themselves. So there are two outcomes:

- **Cure:** a small loss, 1%.
- **Forced sale:** the lender sells the home and keeps what is left after costs.

LGD = chance of sale x (shortfall / EAD) + chance of cure x 1%

**Number: the waterfall.** The same loan. Prices are down 30% at default and 35% when the home sells a year later.

| Step | $ |
|---|---|
| Value when sold: 720,000 x 65% | 468,000 |
| Less a 10% forced-sale discount, 3% sale costs and 2% holding costs | 399,204 |
| Discounted one year at 7.2% | 372,392 |
| EAD | 557,220 |
| **Shortfall** | **184,828** (33.2% of EAD) |
| Chance of a forced sale | 72.8% |
| **LGD** = 72.8% x 33.2% + 27.2% x 1% | **24.4%** |

**The hockey stick.** A 75% LVR loan with prices flat: LGD is 0.7%. Prices down 15%: 3.8%. Down 30%: 7.9%. The equity
absorbs the first part of the fall. After it runs out, nearly every extra dollar lost is the lender's.
(Here the loan defaults today and prices fall during the year before the sale.)

**Why this choice.** The home is valued when it is **sold**, not when the borrower defaults, because prices keep
falling in between. Money that arrives a year later is **discounted**, because a dollar later is worth less than
one now.

**Q. Why is mortgage LGD so low in normal times?**
"The equity absorbs the loss, and most defaults cure. That is also why it is misleading: it stays low until prices have
fallen past the equity, then rises quickly."

**Q. What is wrong with using one average LGD?**
"The loans most likely to default are also the ones that lose the most when they do. An average misses that. It also
stays still when prices fall, and that is when LGD jumps."

**Limit.** Every LGD setting is judgement or a benchmark. Forced sales also do not push prices down further.

---

## 8. LMI and the Home Guarantee Scheme

- **Lenders mortgage insurance (LMI)** protects the **lender**, not the borrower, though the borrower pays for it. It is
  usual above an 80% LVR.
- **The Home Guarantee Scheme** (also called the Australian Government 5% Deposit Scheme) lets eligible buyers borrow with
  a small deposit. The government guarantees part of the loan, up to 15% of the property value for first home buyers.

**Gross LGD** is before these pay. **Net LGD** is after.

**In this project.** Insurers and the government pay about half of the SEVERE loss: $486m before, $243m after.

**Why this choice.** LMI pays **66%** of a shortfall. That is the recovery rate the Reserve Bank used for insured loans
in its published bank stress model (RDP 2022-03). It was 85% at first, which let insurance absorb too much. The
guarantee is assumed to pay in full, because the Commonwealth stands behind it.

**Q. Why show both numbers?**
"Net is what the lender loses if everyone pays. Gross shows how much depends on insurers who would be hit by the same
downturn at the same time."

---

## 9. Expected loss

**Expected loss (EL) = PD x EAD x LGD**, for each loan and quarter, then added up.

It is an average, not a prediction for one loan. A single loan either defaults or it does not. Over 50,000 loans the
average means something.

**Loss rate** = expected loss / starting balance. In SEVERE over three years it is $243m / $18.5bn = **1.31%**.

**Why loan by loan?** The same loans have a high PD **and** a high LGD, at the same time. Averages lose that link.
Multiply the book's simple averages and you get well under half the true loss.

**Why did the loss rise?** Splitting the change into causes is called **attribution**. The order matters: with PD tripled
and LGD doubled, a loss of 100 becomes 600. Change PD first and it seems to add 200. Change it second and it seems to
add 400. Take the average, 300, and give LGD its average, 200. They add to exactly 500. This is the **Shapley** method.

**In this project.** From Baseline to SEVERE, about half of the rise is PD and half is LGD. EAD is almost nothing.

**Q. Expected loss, unexpected loss and stress loss: what is the difference?**
"Expected loss is the average, a cost of doing business covered by pricing and provisions. Unexpected loss is how much
worse than average it could get, which is what capital is for. A stress loss is the expected loss *if* one particular
bad story happens."

**Q. Is this the same as a provision?**
"No. An accounting provision under AASB 9 uses stages, discounting and several weighted scenarios. Mine is one scenario
at a time, with no accounting rules." (See section 14.)

---

## 10. Capital and the CET1 ratio

**Capital** is the owners' money. It absorbs losses, so depositors do not have to. The strongest kind is **Common Equity
Tier 1 (CET1)**: mostly shares and retained profit.

**CET1 ratio = CET1 capital / risk-weighted assets (RWA)**

**RWA** scales each loan by its risk. $100 of loans with a 20% risk weight counts as $20.

**The two squeezes.** In a downturn, losses shrink the top **and** riskier borrowers grow the bottom.

**Number.** SEVERE in quarter 4, in $m:

| | Capital | RWA | Ratio |
|---|---|---|---|
| Start | 412.6 | 3,751 | 11.0% |
| Only the losses (34.6) | 378.0 | 3,751 | 10.1% |
| Only the higher RWA | 412.6 | 4,833 | 8.5% |
| **Both** | **378.0** | **4,833** | **7.8%** |

Early on, the higher RWA does most of the damage. Later, the losses do.

**The lines that matter**

| Line | Level | Meaning |
|---|---|---|
| Minimum | 4.5% | APRA's floor for CET1 |
| Buffer line | 9.25% | 4.5% + 3.75% conservation buffer + 1% countercyclical buffer. Below it, dividends and bonuses are restricted |
| Largest banks | 1 point higher | The extra buffer for the major banks. Not in the project |

Falling into the buffer is not failure. It is there to be used. It does limit what a bank can pay out.

**Where the risk weight comes from.** Large banks may use their own PD and LGD in APRA's formula (the **internal
ratings-based**, or IRB, approach, in standard APS 113). In words:

1. Take the borrower's normal yearly PD, say 1%.
2. Ask what it would be in a 1-in-1,000 bad year. The formula says about 11%.
3. Subtract the 1% already expected. That leaves 10%.
4. Multiply by LGD, say 20%. This is **K**: about 2.0% of the loan.
5. Convert to a risk weight: K x 12.5 x 1.4 for owner-occupiers paying principal (1.7 for most others) = 35%. A final
   factor of 1.1 makes it 38.6%.

The **asset correlation** of 15% says how far borrowers get into trouble together. If every default were independent, the
bad year would look like the average year, and little capital would be needed.

**Why these choices**

- **Floors.** APRA does not allow a mortgage LGD below 10% in the formula, so good years cannot make loans look free of
  risk.
- **LMI.** Banks using their own LGD cannot count insurance payouts in it. They get a 20% cut to LGD for insured loans above
  80% LVR.
- **Point-in-time weight of 25%.** The risk weights follow the scenario only a quarter of the way, because real ratings move
  slowly. This is judgement, and the capital result depends heavily on it.
- **11% starting ratio.** In the range large Australian banks report.

**Profit comes first.** A lender earns money before it loses any. The engine leaves profit out so you see the credit loss alone.
The dashboard assumes 1% a year.

| SEVERE | 3 years, no profit (engine, workbook) | 5 years, 1% profit, 30% tax (dashboard) |
|---|---|---|
| Expected loss | $243m, 1.31% | $267m, 1.44% |
| Loans defaulting | 9.0% | 12.0% |
| Lowest CET1 | 4.0% | 9.3% |

Always say which one you are quoting. The dashboard also holds back dividends while capital is recovering.

**Q. Why did capital fall by more than the loss?**
"Because risk weights rose as well. Losses take from the top of the ratio, and riskier borrowers add to the bottom."

**Q. If PD goes up, can the ratio improve?**
"It can look that way. I set starting capital as 11% of starting RWA, so a higher PD today also gives the bank more starting
capital. That is why I look at dollars as well as the ratio."

**Limit.** This is a mortgage book on its own, not a bank. It has no business loans, no market risk and no other income.

---

## 11. Reading the results

What to say when someone shows you the screen:

1. **The answer.** "Under Worst, the lender loses about 1.4% of the book over five years. Its capital ratio falls from 11% to
   about 9.3%, just above the line where dividends are restricted."
2. **What drives it.** "About half is more defaults and half is bigger losses on each one."
3. **Where it sits.** "New, high-LVR loans, and suburbs with weaker job markets."
4. **How sure I am.** "The ranking is more reliable than the size. The biggest unknown is how strongly defaults respond to
   unemployment."
5. **What I would do.** "Watch new lending above 90% LVR in the weaker areas, and check how firm the insurance cover is."

**Is it believable?** It sits near published Australian results. The three-year loss is 1.26% on the dashboard. The Reserve
Bank's 2022 exercise found about 1.1%, with a similar shock. APRA's 2020 test found about 2%, with a harsher one.

---

## 12. Challenging the result

A stress test is only as good as the attempt to break it.

| Method | Question | What this project found |
|---|---|---|
| **One shock at a time** | Which shock matters most? | House prices add $85m, unemployment $9m, rates $1m |
| **All together** | Do they compound? | $233m, 2.5 times the sum of $95m |
| **Change one assumption** | Which judgement matters most? | Doubling the jobs sensitivity lowers the capital low point by 4.6 points |
| **Reverse stress test** | How bad before it breaks? | About half of SEVERE reaches the buffer line: unemployment 7.4%, prices -18% |

The last row is without any profit. With profit the lender can take more.

**Q. What is a reverse stress test for?**
"It starts from failure and works back to what would cause it. That stops you choosing a comfortable scenario, and it gives
managers something definite to watch."

**Q. Which assumption worries you most?**
"How strongly defaults respond to unemployment. It has one of the largest effects and the least evidence behind it."

Try these yourself with experiments E1 to E11 in the workbook.

---

## 13. Limits: say these first

Raising the weaknesses yourself shows you understand the model better than any formula does.

1. **The data is made up.** Real suburb boundaries, invented suburb risk. The map shows where my assumptions put the risk.
2. **The models are judgement.** They are benchmarked to published results, not estimated or back-tested.
3. **The book stands still.** No new loans, no refinancing, no early repayment.
4. **No feedback.** Forced sales do not push prices down. The bank does not react.
5. **Incomes are flat**, and savings are not run down.
6. **The capital view is simplified.** It is a mortgage book, not a bank.
7. **No probabilities.** Scenarios are stories.
8. **Nobody independent has checked it.**

**Limitation, assumption or bug?** A limitation is something you left out and know about. An assumption is something you chose
and can argue for. A bug is simply wrong. Keep them separate when you talk.

---

## 14. Neighbouring ideas you may be asked about

The project does not include these. Know what they are and why they are missing.

- **AASB 9 provisions.** The accounting rule for expected credit losses. **Stage 1:** performing, so hold 12 months of
  expected loss. **Stage 2:** risk has risen significantly since the loan was made, so hold lifetime expected loss. **Stage 3:**
  already impaired, also lifetime. Banks weight several scenarios. The same PD, LGD and EAD engine could feed it.
- **Standardised approach (APS 112).** Smaller banks use risk weights from a table, mostly based on LVR and loan type, not their
  own PD and LGD.
- **Monte Carlo.** Run thousands of random economic paths to get a range of losses and how likely each is. It needs a model of how
  rates, prices and jobs move together. I left it out to keep the scope on "what happens if".
- **Back-testing.** Compare predictions with what happened. It is impossible with made-up data.
- **Discrimination and calibration.** Two tests of a PD model. Does it **rank** borrowers correctly (often measured by the Gini)?
  Is the **level** right? A model can pass one and fail the other.
- **Model risk and validation.** Someone independent checks the idea, the data, the build and the results.
- **Concentration risk.** Too much in one place or group. The suburb map is a concentration view.
- **Liquidity risk.** Running out of cash, which is different from running out of capital. Not covered here.

---

## The hard questions

**Your data is fake. Why should I care?**
"You should not trust the level of the losses. You can judge the method: how a shock moves through to capital, how the risks
interact, and how I tested it. Every input can be replaced with real data."

**Did AI build this?**
Say what is true for you, plainly. For example: "Yes, I used an AI assistant for most of the code. I decided what it should
answer, chose between options, questioned the assumptions and reviewed each stage. I can explain any part, and I rebuilt the core
in Excel to make sure I understood it." Claim the last sentence only once you have done it.

**Could you do this without AI?**
"The core, yes: I can build the chain in a spreadsheet from a blank page. A dashboard like this would take me much longer."
Again, make it true first. File 3 is how.

**What is the biggest weakness?**
"There is no real default data, so the sensitivities are judgement. The one I would fix first is unemployment, because it
moves the answer most."

**What did you get wrong along the way?**
"My first version let 16.8% of loans default over five years, close to what Ireland saw in a much worse crisis. I compared it with published
Australian stress tests and found two causes: the jobs effect was too strong, and it was counted twice. Insurance was also too
generous. After fixing them, defaults are 12.0%. The final loss barely moved, from 1.60% to 1.44%, so the total had looked right
for the wrong reasons."
This is a strong story. Learn it well.

**What would you do with another month?**
"Get real suburb data, estimate the PD on real defaults if I could get them, then add early repayment and new lending."

**A director asks: are we safe?**
"In this scenario, yes, but only just: 9.3% against a line of 9.25%. That margin is much smaller than the uncertainty in the
model, so I would not lean on it. I would look at how fast we could act if unemployment passed 7%."

**What would make you change your mind?**
"Real data showing defaults react to unemployment much more, or less, than I assumed."

---

## Glossary

| Term | Meaning |
|---|---|
| ADI | Authorised deposit-taking institution: a bank, building society or credit union |
| APRA | The regulator that sets bank capital rules in Australia |
| APS 113, APS 112 | APRA's capital standards: using own models, and using set risk weights |
| Arrears | Being behind on repayments |
| Basis point (bp) | One hundredth of a percentage point |
| Beta | How strongly a suburb's prices move with the state |
| CCF | Share of an unused limit assumed to be drawn before default |
| CET1 | The strongest form of bank capital |
| Cure | A loan in default that recovers without a forced sale |
| DSR, DTI, LVR | Repayments / income, debt / income, loan / value |
| EAD, LGD, PD | How much is owed at default, share lost, chance of default |
| K | Capital needed for each dollar of loan, in the IRB formula |
| LMI | Lenders mortgage insurance |
| Log-odds | The score that the logistic formula turns into a probability |
| RWA | Loans scaled by their risk |
| SA2 | A suburb-sized area defined by the ABS |
| Trough | The lowest point, usually of the CET1 ratio |
| Workout | The time from default to selling the home |

**Sources to check before an interview:** [APRA's capital buffers explainer](https://www.apra.gov.au/capital-buffers-banking),
[APRA's macroprudential settings, November 2026](https://apra.gov.au/news-and-publications/update-apras-macroprudential-settings-november-2026),
[APS 113 (applies from 1 January 2027)](https://www.apra.gov.au/system/files/2026-11/APS%20113%20Capital%20Adequacy%20Internal%20Ratings-based%20Approach%20to%20Credit%20Risk%20-%20clean.pdf),
[Home Guarantee Scheme](https://www.housingaustralia.gov.au/home-guarantee-scheme). The stress test benchmarks are listed with
their sources in [stress_engine/README.md](../../stress_engine/README.md).
