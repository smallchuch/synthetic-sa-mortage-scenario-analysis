# Do the same analysis on another portfolio

The method does not belong to mortgages. This is the recipe, with a worked example for car loans.

---

## 1. The question comes first

Finish this sentence before you open Excel:

> *If ______ happens, how much could we lose on ______, over ______, and can we absorb it?*

For example: "If unemployment doubles, how much could we lose on our car loans over two years, and does our profit cover it?"

Then ask: **what decision will this help someone make?** If you cannot say, stop there.

---

## 2. The recipe

1. **Get the book.** One row for each loan or customer.
2. **Ask what makes them stop paying.** Write down three to six reasons.
3. **Ask what you get back if they do.** Collateral, guarantees, insurance or nothing.
4. **Pick the shocks** that connect to those reasons, and write the story.
5. **Turn each shock into a change in each loan.** Repayment, income, value.
6. **PD, EAD, LGD.** Simple versions, each with a written reason.
7. **Multiply and add up** in total, by quarter and by group.
8. **Compare it with something.** Profit, provisions, capital or a limit.
9. **Challenge it.** One shock at a time, one assumption at a time, then work back from failure.
10. **Write it up:** the answer, what drives it, where it sits, what you do not trust, what to do.

Steps 2, 3 and 4 are the thinking. The rest is arithmetic you can now do.

---

## 3. What stays and what changes

**Always the same:** the chain, the loan-by-period table, survival, PD x EAD x LGD, a written reason for every setting, the challenge tests,
and saying the limits first.

| Portfolio | What drives default | EAD | LGD | Shocks to use |
|---|---|---|---|---|
| **Mortgages** | Repayments, jobs, equity | About the balance | Low, then jumps when equity is gone | Rates, jobs, house prices |
| **Car loans** | Jobs, income | The balance | Medium to high. Cars lose value fast | Jobs, used car prices |
| **Credit cards** | Jobs, how much of the limit is used | Much more than the balance: people draw the limit | High, no collateral | Jobs, living costs |
| **Personal loans** | Jobs, other debts | The balance | High, no collateral | Jobs, rates |
| **Small business loans** | Cash flow, industry | Overdraft use climbs before default | Depends on security and guarantees | Sales, costs, rates |
| **Commercial property** | Rent against interest, refinancing | Balance plus undrawn building loans | Depends on property value | Rents, vacancies, values, rates |
| **Money owed by customers (invoices)** | One big customer failing | Unpaid invoices | Medium to high | Sector downturn, a large customer failing |

**Large single exposures** need care. With thousands of small loans, an average works. With 20 big ones, look at each by name and ask
"what if the largest two fail?"

**Capital rules differ too.** Cards, business loans and property have their own formulas or risk weights. Do not reuse the mortgage
multipliers of 1.4 and 1.7.

---

## 4. Worked example: one car loan

A $25,000 loan on a car worth $24,000, at 10% interest. These settings are invented for the exercise.

| Step | Today | Stress: unemployment up 4 points, used car prices down 20% |
|---|---|---|
| PD, one year | 2.0% | 4.4% (2.2 times) |
| EAD | $25,000 | $25,000 |
| Car value | $24,000 | $19,200 |
| After a 15% auction discount | $20,400 | $16,320 |
| After 8% costs | $18,768 | $15,014 |
| Discounted 3 months | $18,326 | $14,661 |
| Shortfall | $6,674 | $10,339 |
| LGD: 70% repossessed, 30% cure at a 2% loss | 19.3% | 29.6% |
| **Expected loss** | **$96** | **$325** |

The loss is 3.4 times higher: PD is up 2.2 times and LGD is up 1.53 times.

**Compare it with the mortgage.** Even today the car does not cover the loan, so LGD starts high. There is no equity cushion, and so no
hockey stick. Jobs matter more than rates, because most car loans have a fixed rate. The workout takes months, not a year.

**In Excel:** take your sheet from [Part 2 of the rebuild](3-rebuild-in-excel.md#part-2-build-a-small-one-from-a-blank-sheet). Replace
the home value with the car value, drop the LVR term from PD, and use your own chance of repossession. Leave capital out, or use the right
rule for that loan type.

---

## 5. What data to ask for

| Need | Fields | If you cannot get it |
|---|---|---|
| The book | ID, balance, limit, rate, end date, product, start date | Use groups instead of loans: 10 to 20 rows can be enough |
| Ability to pay | Income, repayments, arrears | Use the arrears rate for each group |
| Security | Type, value, date valued | Use an assumed value and test it |
| History | Defaults and recoveries by year, including a bad year | Use published figures and say so |
| Shocks | Past worst levels, published stress tests | ABS, Reserve Bank and APRA publish these |

**Check it before you model it.** Does the total match the ledger? Any duplicates? Any negative or blank balances? Any dates in the future?
Any value that is the same on every row?

---

## 6. Where each number comes from

Tag each setting. An interviewer or a manager can then see at a glance what to trust.

| Tag | Meaning | Example |
|---|---|---|
| Estimated | Fitted to your data | PD from ten years of defaults |
| Benchmarked | Set to match published results | Stress defaults near a regulator's test |
| Calibrated | Adjusted to hit a known total | Average PD equals last year's default rate |
| Regulatory | Set by a rule | A capital floor |
| Judgement | Chosen by a person, with a reason | Auction discount of 15% |

---

## 7. Common mistakes

- **Adding up PDs** across periods. A loan can default only once, so use survival.
- **Using average PD x average LGD.** In this project it gives $94m where the true answer is $243m.
- **Valuing the security at today's price.** Use the price when you would sell it.
- **Mixing yearly and quarterly rates.** Quarterly PD = 1 - (1 - yearly PD)^(1/4).
- **Changing two things at once**, so you cannot tell which one mattered.
- **Counting insurance or a guarantee twice**, or assuming it always pays.
- **Quoting too many decimals.** "About 1.3%" is more honest than "1.3094%".
- **Hiding the baseline.** Always show the calm case next to the stress.

---

## 8. A one-page write-up

```text
QUESTION     If [shock], how much could we lose on [portfolio] over [period]?
ANSWER       About $[x], or [y]% of the book, against $[z] in a normal period.
             Our [profit / provisions / capital] of $[a] does / does not cover it.
WHAT DRIVES IT   [Main driver], then [second]. Together they cost more than apart.
WHERE IT SITS    [Group] holds [b]% of the balance but [c]% of the loss.
WHAT I DO NOT TRUST   [The weakest assumption]. If it is wrong by [d], the loss becomes $[e].
WHAT I SUGGEST   [One action] now. Watch [one indicator] and act if it reaches [level].
```

---

## 9. Practice brief

Do this on paper or in Excel, then ask Copilot to play the sceptical manager.

> A lender has $40m of personal loans to 4,000 customers. They have no security. Last year 3% defaulted and it recovered 30 cents in the
> dollar. It earns 5% a year on the balance before losses. Management asks: "What if unemployment doubles?"

**One good answer**

- Today: 40m x 3% x 70% = **$0.84m** a year. Profit before losses is $2.0m, so $1.16m is left.
- Stress: suppose PD goes to 7% and recovery drops to 20 cents, because more people are in trouble at once. 40m x 7% x 80% = **$2.24m**.
- Profit no longer covers it, by **$0.24m**. Capital has to take the rest.
- Working back from failure: with recovery at 20 cents, profit is used up when PD reaches 2.0 / (40 x 0.8) = **6.25%**, about twice today's.
- What I do not trust: the 7%. I would look for the lender's own defaults in a past downturn.
- What I suggest: agree now which new loans to stop writing if defaults pass 4.5%.

**Q. How would you apply your project to our portfolio?**
"I would keep the chain and change the drivers. First I would ask what makes your customers stop paying and what you recover when they do.
Then I would build a small version on groups of loans in a spreadsheet, show it to the people who know the book, and only then build anything
bigger."
