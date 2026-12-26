# Learning this repo

A self-study course for the whole project: the modelling ideas and the code that carries them.

| File | What it is |
|---|---|
| **[workbook.md](workbook.md)** | 14 topics, each with concepts, questions, code reading, small hands-on tasks and interview questions, then four capstones |
| **[answers.md](answers.md)** | A short answer check for every item. Look after you have tried |
| **[lab.py](lab.py)** | A ready-made Python session, so the hands-on tasks are a few lines each |

The formulas and a "why this choice" for each setting are in
[stress_engine/README.md](../../stress_engine/README.md) and the `*_config.json` files beside it. What
the project does not do is in [LIMITATIONS.md](../LIMITATIONS.md).

## Set up (once)

In Windows PowerShell, from the repo folder:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -i docs/learning/lab.py
```

You get a `>>>` prompt with everything loaded. Paste a snippet, and press Enter once more if you see
`...`. Type `exit()` to leave.

**No Python on your work machine?** The concepts, questions, code reading, by-hand tasks and interview
items need only a browser. Do the hands-on tasks at home, or watch the same effects in the
[live app](https://synthetic-sa-mortage-scenario-analysis-dnaefhyvxuedgckyidrwma.streamlit.app).

## How to work through a topic

1. Read the concepts. Say each one aloud in your own words.
2. Answer the questions in writing, without looking and without Copilot.
3. Do the code reading with the file open.
4. For hands-on tasks, write your prediction down first. A wrong prediction is where the learning is.
5. Check [answers.md](answers.md). Mark each item right, partly right or wrong, and note the weak ones.
6. Start the next session by redoing the weak ones.

## Using Copilot

Open the repo folder in VS Code and use Copilot Chat. If there is a mode picker, choose **Ask**, so it
explains and does not edit files. Give it the file you are studying: type `#` and the file name, or
select the code before you ask. If your Copilot cannot see the repo, paste the function in.

Three habits:

- **Try first.** If Copilot answers for you, you have learned that Copilot knows it.
- **Make it point.** Ask for the exact lines behind a claim. It can be confidently wrong about this code, so the code and your own run win.
- **Turn off inline suggestions** for hands-on tasks, or it will finish them before you think.

Keep work data out of it: use only this synthetic project.

### Prompts to paste

**Start of a session**

```text
You are my tutor for this repo, a mortgage stress test on a synthetic South Australian loan book.
I want to understand it well enough to defend it in an interview without help.
Today's topic is [topic name] in docs/learning/workbook.md.
Rules: ask me one question at a time and wait. Do not give an answer until I have tried.
If I am wrong, give a hint first. Use plain language. Point to the file and function for any
claim about the code, and say so if you are not sure.
Do not edit any files. Start with the first question.
```

**Explain a function**

```text
Explain [function] in [file]. First the job it does, in one sentence.
Then the inputs and outputs. Then walk through it in small steps with one worked example using
simple numbers. Finish with one question to check I understood.
```

**Trace the flow**

```text
I think the call path from [start function] to [end function] is: [my attempt].
Check it against the code. Tell me only which step is wrong or missing, not the full answer.
```

**Mark my answer**

```text
Question: [paste the question]
My answer: [paste mine]
Compare it with the item with the same ID in docs/learning/answers.md and with the code.
Say right, partly right or wrong. Quote what I missed. Then ask one harder follow-up.
```

**Give me a hint**

```text
I am stuck on [item ID]. Give me the smallest hint that moves me forward. Not the answer.
```

**Predict, then run**

```text
Before I run this I predict: [prediction, and why].
Here is the output: [paste].
Do not explain it yet. Ask me what surprised me, then help me find the lines of code that caused it.
```

**Challenge me**

```text
Act as a sceptical model validator. Pick one assumption from [config file] and challenge it.
Push back on my answer twice, then tell me how a strong candidate would have replied.
```

**Mock interview**

```text
Interview me for a senior credit risk or stress testing role, using this repo as my project.
Ask eight questions, one at a time: two on concepts, two on the code, two on assumptions, one on
limits, one on communication. Do not comment until the end. Then score each answer out of 5 and
name my two weakest areas.
```

**Quick revision**

```text
Give me ten quick-fire questions across topics [numbers] in docs/learning/workbook.md.
One at a time. Tell me right or wrong straight away and keep score.
```

## Study plan

Fifteen sessions of about 45 minutes. Three a week takes five weeks; one every weekday takes three.
Go at the pace that sticks.

| Session | Do | You should be able to |
|---|---|---|
| 1 | Set up, topic 0 | Draw the chain from memory and name the file for each stage |
| 2 | Topic 1 | Say which loans are risky and why |
| 3 | Topic 3 | Build a path by hand and defend a scenario |
| 4 | Topic 4: concepts, questions | Trace a rate rise to a PD |
| 5 | Topic 4: code, hands-on | Explain one borrower's PD term by term |
| 6 | Topics 5 and 6: concepts, questions | Work a loss waterfall by hand |
| 7 | Topics 5 and 6: code, hands-on | Explain the hockey stick, and gross against net |
| 8 | Topic 7 | Say why losses rose, and why averages mislead |
| 9 | Topic 8: concepts, questions | Explain the two squeezes on the ratio |
| 10 | Topic 8: code, hands-on | Compute one risk weight by hand |
| 11 | Capstone C1 | Rebuild one loan without help |
| 12 | Topic 9 | Name the assumptions that matter most |
| 13 | Topics 2 and 11 | Explain the map honestly and demo the app |
| 14 | Topics 10 and 12 | Say how Monte Carlo would fit, and how you know the code is right |
| 15 | Topic 13, capstones C2 to C4 | Tell the story, limits first |

**Only have one week?** Sessions 1, 4, 6, 8 and 9, then the interview questions in topics 3, 9 and 13.

## Progress

Tick these in your own copy, on a branch or in a notes file.

- [ ] 0 Map of the repo
- [ ] 1 Loan book
- [ ] 2 SA2 geography
- [ ] 3 Scenario design
- [ ] 4 PD
- [ ] 5 EAD
- [ ] 6 LGD
- [ ] 7 Expected loss and attribution
- [ ] 8 Capital
- [ ] 9 Challenge and reverse stress testing
- [ ] 10 Monte Carlo
- [ ] 11 Dashboard
- [ ] 12 Code patterns and tests
- [ ] 13 Model risk and the story
- [ ] C1 One loan by hand
- [ ] C2 A tiny engine from a blank file
- [ ] C3 Mock interview
- [ ] C4 Teach it

**You are done when** you can, without notes: draw the chain, rebuild one loan, explain any function in
`stress_engine/` after a minute with it, name the three assumptions that matter most, and say what is
wrong with the project before anyone asks.

**Weak spots log**

| Date | Item | What I got wrong | Redo on |
|---|---|---|---|
| | | | |
