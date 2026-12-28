# Rebuild it in Excel

Part 1 uses the ready-made workbook. Part 2 builds a small version from a blank sheet. Part 2 is the one that proves to you, and to an
interviewer, that you can do this without help.

---

## Part 1. Use the workbook

Open [mortgage_stress_test.xlsx](mortgage_stress_test.xlsx). It has ordinary formulas, no macros and nothing to install.

| Tab | What to do there |
|---|---|
| One loan | Pick a loan and a quarter. Read down and say each step aloud |
| Practice | 35 steps on one borrower. Type formulas in the yellow cells and the next column marks them |
| Results | The 20 loans added up. At the bottom are the full project's headline numbers |
| Scenario | Pick a scenario, change how severe it is, or type your own in the MINE row |
| Settings | Every assumption, its type and its reason |
| Loans, Calc | The data and all the workings |
| Engine check | Compares each loan with the Python engine |
| Answers | Worked solutions. Look last |

**Read a formula.** Settings have names, so formulas read almost like sentences: `=pd_dsr*MAX(…-pd_dsr_from,0)`. To see where a name
lives, choose **Formulas > Name Manager**.

### Experiments

These use the 20 loans. **Write your guess first.** Undo each change before the next one.
Starting point: SEVERE, loss **$151,717** (1.69%), lowest CET1 **3.60%**.

| ID | Change | Loss | Lowest CET1 | The lesson |
|---|---|---|---|---|
| E1 | Pick BASE | $6,451 | 10.93% | Even calm times have some loss |
| E2 | Pick RATE_200 | $23,129 | 9.31% | Rates hurt payments, but homes still cover most debts |
| E3 | Pick HPI_30 | $57,167 | 7.59% | Mostly bigger losses on each default |
| E4 | Severity 50% | $29,598 | 9.30% | Half the shock, a fifth of the loss |
| E5 | LMI pays 50% | $174,413 | 2.64% | Insurance is a promise |
| E6 | Jobs coefficient 0.30 | $286,119 | -2.09% | The biggest judgement. Below zero means capital is all gone |
| E7 | Workout 8 quarters | $171,199 | 2.78% | Slow sales cost more |
| E8 | Profit 1%, tax 30% | $151,717 | 8.94% | Same loss. Profit absorbs it first |
| E9 | Point-in-time weight 0% | $151,717 | 4.87% | Same loss, steadier risk weights |
| E10 | Point-in-time weight 100% | $151,717 | 1.48% | Same loss, very different ratio |
| E11 | Goal Seek on severity | about $30,500 | 9.25% | It takes about 51% of SEVERE to reach the buffer line |

For E11, on the Scenario tab choose **Data > What-If Analysis > Goal Seek**. Set cell `K5` to value `0.0925` by changing cell `B5`.
Your workbook may differ from the table by a few dollars, because of rounding.

These 20 loans are not a fair sample. The direction of each result matches the full project. The sizes do not.

---

## Part 2. Build a small one from a blank sheet

Five loans, one stressed year, one sheet. Allow 45 minutes the first time. Aim for 20.

It is simpler than the project on purpose: one year instead of quarters, fewer PD factors, made-up settings.

### Step 1. Settings

Type these in columns A (label) and B (value).

| Cell | Label | Value |
|---|---|---|
| B3 | Stress switch (0 = today, 1 = stress) | `0` |
| B4 | Rate change, points | `=B3*1` |
| B5 | House price change | `=B3*-30%` |
| B6 | Unemployment change, points | `=B3*4` |
| B8 | PD starting point | `-4.8` |
| B9 | PD: repayments above 30% of income | `6` |
| B10 | PD: unemployment | `0.15` |
| B11 | PD: LVR above 80% | `3` |
| B12 | Value lost in a sale (discount, costs, time) | `18%` |
| B13 | Insurance pays | `66%` |
| B14 | Starting capital ratio | `11%` |
| B15 | How far risk weights follow the stress | `25%` |

### Step 2. The loans

Headings in row 17, loans in rows 18 to 22.

| A Loan | B Balance | C Value | D Rate % | E Months left | F Income | G Insured |
|---|---|---|---|---|---|---|
| A | 540000 | 720000 | 6.2 | 324 | 150000 | 0 |
| B | 610000 | 650000 | 6.4 | 350 | 140000 | 1 |
| C | 220000 | 800000 | 6.2 | 180 | 110000 | 0 |
| D | 430000 | 520000 | 6.5 | 340 | 98000 | 0 |
| E | 350000 | 600000 | 6.3 | 300 | 125000 | 0 |

### Step 3. The chain

Type these in row 18, then fill down to row 22.

| Column | What | Formula |
|---|---|---|
| H | Repayment | `=PMT((D18+$B$4)/1200,E18,-B18)` |
| I | Repayments / income | `=H18*12/F18` |
| J | LVR | `=B18/(C18*(1+$B$5))` |
| K | Log-odds | `=$B$8+$B$9*MAX(I18-0.3,0)+$B$10*$B$6+$B$11*MAX(J18-0.8,0)` |
| L | PD, one year | `=1/(1+EXP(-K18))` |
| M | EAD | `=B18*(1+(D18+$B$4)/1200*3)` |
| N | Shortfall if sold | `=MAX(M18-C18*(1+$B$5)*(1-$B$12),0)` |
| O | Chance of a sale | `=1/(1+EXP(-(-0.85+6*(M18/(C18*(1+$B$5))-0.8))))` |
| P | LGD | `=O18*N18*(1-G18*$B$13)/M18+(1-O18)*0.01` |
| Q | Expected loss | `=L18*M18*P18` |
| R | K | `=MAX(P18,0.1)*(NORMSDIST((NORMSINV(L18)+SQRT(0.15)*NORMSINV(0.999))/SQRT(0.85))-L18)` |
| S | RWA | `=B18*R18*12.5*1.4*1.1` |

Add totals in row 23: `=SUM(B18:B22)`, and the same for columns Q and S.

### Step 4. Check today (switch = 0)

| Loan | PD | LGD | Expected loss | RWA |
|---|---|---|---|---|
| A | 0.82% | 0.75% | 33 | 90,950 |
| B | 1.47% | 2.95% | 269 | 151,498 |
| C | 0.82% | 0.98% | 18 | 37,054 |
| D | 1.12% | 1.50% | 73 | 89,273 |
| E | 0.82% | 0.89% | 26 | 58,949 |
| **Total** | | | **419** | **427,723** |

Type today's total RWA, `427723`, into cell B25 as a plain number. The stress run needs it.

### Step 5. Turn on the stress (switch = 1)

| Loan | Repayments / income | LVR | PD | LGD | Expected loss |
|---|---|---|---|---|---|
| A | 30.3% | 107% | 3.33% | 17.9% | 3,276 |
| B | 36.5% | 134% | 10.08% | 12.7% | 7,928 |
| C | 21.8% | 39% | 1.48% | 1.0% | 32 |
| D | 37.4% | 118% | 6.84% | 26.5% | 7,954 |
| E | 24.4% | 83% | 1.63% | 1.9% | 108 |
| **Total** | | | | | **19,298** |

The loss goes from $419 to $19,298, which is 0.90% of the $2,150,000 book. Stressed RWA is 1,759,106.

**Before you read on, answer these:**

1. Loan B has the highest PD. Why is its loss about the same as loan D's? *(It is insured, so its LGD is less than half of D's.)*
2. Loan C has the same shocks and almost no loss. Why? *(An LVR of 39%. The home covers the debt.)*
3. PD rose about 7 times for B, and its loss about 29 times. Why? *(LGD rose too, and they multiply.)*

### Step 6. Capital

| Cell | What | Formula | Answer |
|---|---|---|---|
| B26 | Starting capital | `=B14*B25` | 47,050 |
| B27 | RWA after the stress | `=(1-B15)*B25+B15*S23` | 760,569 |
| B28 | Capital ratio | `=(B26-Q23)/B27` | 3.65% |
| B29 | If only the losses had happened | `=(B26-Q23)/B25` | 6.49% |
| B30 | If only RWA had risen | `=B26/B27` | 6.19% |

Set B15 to 100% and the ratio falls to 1.58%. One judgement about risk weights moves the answer that much.

### Step 7. Make it yours

1. Change one setting at a time and write down the loss. Which one matters most?
2. Use Goal Seek to find the price fall that takes B28 to 9.25%. Type a number over the formula in B5 first.
   *(About -4%. The other two shocks have already used most of the room.)*
3. Turn B5 to -15%. Is the loss half? Explain why not. *(It is 4,564, about a quarter. Equity absorbs the first part.)*
4. Add a second year. PD applies only to loans still performing: multiply by (1 - last year's PD).
5. Add a column for suburb and total the loss with SUMIFS.

### Say it in one breath

"Shock the repayment and the home value. Score the PD. Work out what is owed and what the sale brings in. Multiply. Take it off capital."

If you can build this from memory, you can honestly say you can reproduce the core of the project.

---

## How the small one differs from the project

| | Small one | Project |
|---|---|---|
| Time | One year | 12 quarters (20 on the dashboard) |
| PD | 3 factors | 12 factors, including savings, job type and arrears |
| Sale costs | One 18% figure | Discount by home type, sale costs, holding costs, discounting |
| Sale price | Same year | A year after default |
| Risk weights | LGD after insurance | LGD before insurance, with a 20% cut for LMI |
| Suburbs | None | Each has its own price and job sensitivity |

---

## Rebuilding the workbook file

Only needed if a setting in `stress_engine/` changes. It needs Python:
`python docs/interview/build_workbook.py --check` rebuilds the file and compares every scenario and experiment with the engine.
