# How the project is set up

Enough to explain the build, find anything in it, and answer "why did you do it that way?" No Python needed.

**See it running:** [the live dashboard](https://synthetic-sa-mortage-scenario-analysis-dnaefhyvxuedgckyidrwma.streamlit.app).
It goes to sleep when nobody uses it, so open it a few minutes before an interview.

---

## 1. The big picture

```text
  MADE-UP LOAN BOOK          SCENARIO
  50,000 loans               rates, prices, jobs
  174 suburb areas           quarter by quarter
          \                    /
           \                  /
        THE LOAN-QUARTER TABLE
        one row per loan per quarter
                  |
       PD  ->  EAD and LGD  ->  EXPECTED LOSS  ->  CAPITAL
                  |
        +---------+----------+
        |                    |
    DASHBOARD            CHALLENGE TESTS
    map, controls,       which assumption matters,
    sheet                how bad before it breaks
```

**The one idea to remember is the loan-quarter table.** 50,000 loans over 12 quarters is about 600,000 rows. Each stage reads
the table and adds columns to it. The Calc tab in the workbook is the same table with 20 loans.

---

## 2. The parts

### The data

| Table | One row for each | Holds |
|---|---|---|
| Loans | loan | balance, rate, term, repayments, LVR, days behind |
| Borrowers | borrower | income, job, savings, credit score |
| Properties | home | suburb area, type, value then and now |
| SA2 areas | suburb area | price level, price sensitivity, unemployment |
| Scenarios | scenario and quarter | the paths |

It is stored in SQLite, a database that lives in one file.

**How the loans were made.** The code draws each loan in a sensible order: the suburb first, then the date, the home, the loan,
its repayments and the borrower's income. Each step depends on the ones before it. That is how a new buyer in an outer suburb ends
up with a high LVR and little saved, instead of everything being random.

**How it stays realistic.** Totals are matched to public figures such as the cash rate and state unemployment. These are
called **calibration anchors**.

**Seed.** A fixed starting number for the random draws. The same seed gives the same loans every time, so if a result changes, the
code or a setting changed.

### The engine

| Stage | File in `stress_engine/` | Job |
|---|---|---|
| 1 Scenario | `scenarios.py` | Turn a few numbers into quarterly paths, then spread them to suburbs |
| 2 PD | `pd_model.py` | Move each loan through the path, then score it |
| 3 EAD and LGD | `lgd_ead.py` | What would be owed and lost if it defaulted that quarter |
| 4 Loss and capital | `expected_loss.py` | Multiply, add up, explain, and track the capital ratio |
| 5 Challenge | `challenge.py` | Change one thing at a time, and work back from failure |

Next to them are four settings files ending in `.json`. Each number has a note saying why it was chosen.

### The dashboard

| Tab | Shows |
|---|---|
| Map | Each suburb area, coloured by loss or another measure, moving through time. Two scenarios side by side |
| Controls | The paths, which you can drag, and the resulting profit, loss and capital |
| Sheet | Every suburb area by every quarter, as a coloured table |

It is built with **Streamlit**, a Python tool for making web apps. The dashboard does no modelling. It asks the engine for
results and draws them.

---

## 3. The whole repository in one table

| Folder | What is in it |
|---|---|
| `data_generation/` | Makes the suburbs and the loans, and checks them |
| `stress_engine/` | The five stages and their settings |
| `dashboard/` | The web app |
| `mapping/` | Suburb boundaries from the ABS, and simple maps |
| `tests/` | Automatic checks that the code still works |
| `docs/` | Limits, technical notes, the learning course and this guide |

You can read all of it on GitHub in a browser. Start with `stress_engine/pd_config.json`: it is nearly plain English.

---

## 4. Why it is built this way

| Choice | Reason |
|---|---|
| Made-up data | Real loan data is private. This can be shared, and nobody can be identified |
| One row per loan per quarter | Risk changes over time, and the same table can be added up by suburb, type or quarter |
| Settings kept apart from code | Anyone can challenge a number without reading code |
| Models that can be swapped | A real PD model can replace the simple one without changing the rest |
| Fixed seed | Results can be repeated exactly |
| The same starting capital in every scenario | Otherwise you could not compare scenarios fairly |
| Dashboard kept apart from the engine | The numbers can be tested without the screen |

## 5. What the code libraries do

| Library | Job | Excel comparison |
|---|---|---|
| pandas | Tables | Sheets, filters and SUMIFS |
| numpy | Fast maths on whole columns | Filling a formula down |
| geopandas | Maps | Map charts |
| Streamlit | The web page | A dashboard tab with controls |
| Plotly | Charts | Charts |
| pytest | Automatic checks | A "should be zero" check cell |

---

## 6. Interview questions

**Q. Walk me through how it is built.** (Aim for two to three minutes.)
"There are three layers. The data layer makes 50,000 realistic loans in real suburb areas. The engine takes a scenario and moves each
loan through it quarter by quarter: chance of default, amount owed, share lost, then loss and capital. The dashboard shows the
result as a map over time. Every setting sits in its own file with a reason next to it, and the models can be swapped out."

**Q. How do you know the code is right?**
"Automatic tests check each stage. I can follow a single loan by hand. I also rebuilt the core as an Excel workbook, and it gives the
same loss for each of 20 loans to within 0.3%, with the gap coming from rounding. That shows the arithmetic is right. It does not show the
assumptions are."
(The Engine check tab shows this. Say "I also have a workbook" until you have rebuilt it yourself.)

**Q. How would you put real data in?**
"The suburb inputs can be replaced with a file of real Census and labour market figures. The loan table would need to match the same
columns. The PD, EAD and LGD models can each be swapped for estimated ones."

**Q. What would it need before a bank could use it?**
"Real data, estimated and back-tested models, independent validation, sign-off and version control over the assumptions, and the rest
of the balance sheet."

**Q. Why Python and not Excel?**
"Excel is good for 20 loans and for showing the logic. With 600,000 rows, repeatable runs, tests and a map, Python is the better tool."
