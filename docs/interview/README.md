# Interview guide: explain it, defend it, repeat it

For learning this project without Python. You need a browser, Excel and, if you like, Copilot.

| File | What it gives you | Read it when |
|---|---|---|
| [1-finance-concepts.md](1-finance-concepts.md) | Every finance idea behind the project, with worked numbers, why each choice was made, and interview questions with answers | First |
| [2-how-it-is-set-up.md](2-how-it-is-set-up.md) | The data, the engine, the dashboard and the files, and how to describe them | Before a "walk me through it" question |
| [3-rebuild-in-excel.md](3-rebuild-in-excel.md) | How to use the workbook, then how to build one like it from a blank sheet | With Excel open |
| [mortgage_stress_test.xlsx](mortgage_stress_test.xlsx) | The core chain as live formulas for 20 loans, with checked exercises and worked answers | With file 3 |
| [4-another-portfolio.md](4-another-portfolio.md) | How to run the same kind of analysis on car loans, cards, business loans or anything else | Last |

To get the workbook: open it on GitHub and choose **Download raw file**. If Excel opens it in Protected
View, choose **Enable Editing**.

There is also a longer Python-based course in [docs/learning](../learning/README.md). Use this folder first.

## A plan that works

About 40 minutes a session.

| Session | Do | Finished when you can |
|---|---|---|
| 1 | File 1, sections 1 to 3. "One loan" tab | Say the chain aloud from memory |
| 2 | File 1, sections 4 and 5. Practice steps 1 to 16 | Turn a rate rise into a PD by hand |
| 3 | File 1, sections 6 to 8. Practice steps 17 to 24 | Explain why LGD is near zero, then jumps |
| 4 | File 1, sections 9 and 10. Practice steps 25 to 35 | Explain the two squeezes on capital |
| 5 | File 1, sections 11 to 14. Experiments E1 to E11 | Name the three assumptions that matter most |
| 6 | File 2, then the hard questions in file 1 | Do the 60-second and 5-minute versions |
| 7 | File 3, part 2: rebuild from a blank sheet | Build it without looking |
| 8 | File 4 on a portfolio you pick | Say what stays and what changes |

**Interview tomorrow?** Read section 1 and "The hard questions" in file 1, do the Practice tab once, and
learn the limits in section 13.

## Using Copilot at work

Copilot can read these files if you paste them in, one file (or one section) at a time. Paste the prompt
first, then the text.

**Tutor**

```text
You are my tutor. I will paste notes about a mortgage stress test I built on made-up data.
I want to be able to explain it in an interview without help.
Ask me one question at a time and wait for my answer. If I am wrong, give a hint before the answer.
Use plain language. Use only the numbers in my notes, and say so if something is not in them.
Start with the first section.
```

**Mock interview**

```text
Interview me for a credit risk or stress testing job using the notes I paste.
Ask eight questions, one at a time: three on concepts, two on my assumptions, two on how I built it,
one on what is wrong with it. Push back once on each answer. At the end, score each out of 5 and
name my two weakest areas.
```

**Excel helper**

```text
I am rebuilding a small stress test in Excel to learn it. I will tell you the step I am on and paste my
formula. Do not write the formula for me. Tell me whether the logic is right, and give the smallest hint
if it is not.
```

Three cautions:

- **Try first, then ask.** If Copilot answers for you, you have not practised.
- **It can be confidently wrong.** Check its numbers against the workbook. Check rules against APRA's site.
- **No real data.** Use only this made-up book. Follow your employer's rules on what goes into AI tools and
  what you may download.

## Which numbers are these?

Everything here uses the recalibrated Worst scenario of December 2026 (LMI pays 66% of a shortfall). If you
see 16.8% defaults or a 3.0% capital low point somewhere, that is an older version. The regulatory settings
were checked against APRA's published pages in December 2026. Check them again before an interview.
