# EvalAGenT

EvalAGenT runs two versions of the EvalGen revibe from CS 269.

| Route | Workflow |
| --- | --- |
| [/control](http://localhost:8765/control) | Start a paper rubric from the assignment brief, grade papers, and revise the rubric. |
| [/experiment](http://localhost:8765/experiment) | Start a paper rubric from two good and two bad examples, grade the same papers, and revise the rubric. |

The delivery rule removed editorial footnotes from all eight previously flagged products. After review, the good rate rose from 92/100 to 100/100 under the historical rubric. The all-good delivered set supports a false-failure rate. Measuring coverage and alignment requires some bad outputs. [Control results and reproduction commands](results/control/README.md)

## Run locally with OpenAI

Install Python 3.11 or newer and the Codex CLI. Run `codex login status` to check for an existing login, or `codex login` to sign in. Both versions use GPT‑6.2 Sol by default through `codex exec`. When Codex is signed in with ChatGPT, these calls use your Codex allowance with that account. Paper text used for rubric induction and grading is sent to OpenAI. [Codex authentication](https://learn.chatgpt.com/docs/auth?surface=cli)

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m evalgen.server
```

Open one of the routes in the table. Use `--model codex/gpt-6.1-terra` or `--model codex/gpt-6-luna` to select a different OpenAI model your account can access. Use `--synth-model` and `--grader-model` to choose them independently. [Codex model IDs](https://learn.chatgpt.com/docs/models)

To generate a fresh five-item product batch with OpenAI, run `python3 -m evalgen.pipeline product --model codex/gpt-6.2-sol --control --limit 5`, which saves both raw and delivered text under `data/outputs/control/`. The published study always reads the frozen first-pass corpus.

## Paper rubric pilot

With four participants, assign two to each arm. With six, assign three to each arm. Send each person their assigned route and a participant ID, such as `/experiment?participant=P03`. Ask each participant to use only their assigned route. Anyone who tried the site before can open the assigned link in a private browser window for a fresh session. Treat the participant as the unit of comparison and the pilot as exploratory.

For a local dry run, click **Reset progress** on the arm you want to repeat. This clears the current arm's progress in your browser. Download completed sessions first if you want to keep them.

1. Both arms use the same assignment brief. In the control, click **Create rubric from brief**. In the experiment, load the four calibration abstracts and label two Good and two Bad before clicking **Learn rubric from examples**.
2. In both arms, review P1 through P6 in order. Use the brief and your own judgment to pick Good, Bad, or Unsure. Click **Submit grade and compare** to record that verdict and reveal the rubric and the model's grade. You can then edit, add, or remove rules and regrade. Selecting an ungraded paper hides the rubric again. Use **Custom practice paper** outside the six-paper pilot to paste, upload, or generate another paper.
3. Complete the in-app survey, download the session JSON, and send the file to the organizer. The file contains calibration labels, rubric versions, revision reasons, per-paper verdicts and checks, and the two 1–7 ratings and free-text survey answer.

### Which papers to use

Use the included synthetic empirical abstracts throughout the pilot. This packet was created for the paper study. The original EvalGen algorithm evaluation used medical transcripts and product reviews, and its user study used entity extraction from tweets. Every participant sees the same six test items in the same order. Use C1 and C2 as good examples and C3 and C4 as bad if you preassign the experiment's labels. If participants choose their own labels, record their actual choices. The shared papers include clear outcomes and cases where reasonable criteria may differ. P3 reports a careful observational result and P5 addresses feasibility with no comparison group. P2 substitutes user impressions for the outcome, P4 uses the wrong denominator for the claim, and P6 reverses the result. Keep these descriptions and the following probes with the organizer. [Calibration and shared papers](ui/pilot-papers.json) · [Organizer-only probes](data/paper-pilot-probes.json)

Count substantive criterion additions, removals, or changes after the participant's first shared-paper grade. Use `after_shared_papers` in the export to identify those revisions. Count changes in meaning even if two appear in the same saved version. Review the initial model verdict against each participant's own first verdict and report how often they agree, excluding Unsure. If time permits, independently grade H1–H4, then run those same probes with each participant's rubric immediately before their first grade and their final rubric using the same evaluator. Report changes in verdicts alongside human agreement on the probes. Summarize results per person and by arm, with the survey as context for why revisions happened.

The earlier example-based demo used different abstracts and is reproducible with `python3 -m evalgen.papers`. [Earlier example texts](ui/sample-papers.json) · [Recorded rubric and judgments](results/experiment/smoke.json)

To use Qwen on your own machine, install Ollama, start `ollama serve`, pull `qwen2.5:3b`, and start the app with `--local-model qwen2.5:3b`. Use `--model ollama/qwen2.5:3b` with the paper CLI. For the historical Claude backend, pass `--synth-model opus --grader-model haiku` with a working Claude Code login.

## Deploy on Vercel

Commit and push the deployment changes, then import `schirica7/cs269-hackathon` as a new Vercel project. Use the repository root, the Flask preset, and the project name `evalagent` if available. Add the variables below to **Production** before deploying. Choose **Preview** too if you want working preview deployments. [Import a Git repository](https://vercel.com/docs/git) · [Configure environment variables](https://vercel.com/docs/environment-variables)

| Variable | Value |
| --- | --- |
| `OPENAI_API_KEY` | An OpenAI API project key with billing and access to the selected model. Hosted calls use the Responses API. |
| `EVALAGENT_ACCESS_CODE` | A strong shared code for the people who should use the site. The browser prompt uses the username `evalagent`. |
| `OPENAI_MODEL` | Optional model ID. The default is `gpt-6.2-sol`. |

Choose **Deploy**, then open `/control` and `/experiment` on the assigned domain. Changes to environment variables apply to new deployments. The app serves both routes from `app.py`. The paper arms save their grades and rubric versions in the browser until participants download them. Hosted PDFs can be up to 4 MB. The Qwen study and its data are available in the repository. [Study writeup](results/control/README.md) · [Vercel Flask runtime](https://vercel.com/docs/frameworks/backend/flask)

Run `python3 -m unittest discover -s tests` for the delivery and paper-workflow regression tests. They use the archived corpus and require no model service.

## Original hackathon project

The original report, Claude-era model responses, grades, assertion bundles and E1–E3 results are archived here. The historical reference grader was an LLM stand-in. The follow-up uses those reference labels wherever the delivered text is identical and records a separate review for each edit. [Hackathon report](REPORT.md) · [Original Claude app](https://claude.ai/artifact/V3f3xUcF359McjCEGxSjxG) · [Original Claude writeup](https://claude.ai/artifact/N7PuG7NEZeSHZehiYu27mq)

Two things are in this repo:

1. **A revibe of EvalGen** (`evalgen/`, `ui/`): criteria suggestion, candidate assertion synthesis (Python functions and
   LLM grader prompts), streaming execution, selectivity / confidence scores, the alternating grading sampler, alignment-based
   selection with an FFR threshold, the Report Card, and the Multi-Eval Table View. The web UI reproduces the Wizard
   (Infer / Manual / Grade First) -> Pick Criteria -> Grade -> Report Card -> Table View flow.
2. **Experiments** (`evalgen/experiments.py`, `results/`): the paper's offline evaluation re-run with today's models, and the
   "change one thing" study: the human grader is replaced by an LLM evaluator agent.

### Historical commands

The original experiments used Claude Code in headless mode. The historical CLI accepts `CLAUDE_BIN` for an explicit binary path. Generation and study commands below target the historical files.

```bash
python3 -m evalgen.pipeline medical --model haiku      # generate outputs for the medical pipeline (84 ACI-Bench transcripts)
python3 -m evalgen.pipeline product --model haiku      # 100 Amazon All_Beauty products with reviews
python3 scripts/build_assertions.py medical haiku      # synthesize (opus) + execute candidate assertions for the paper's criteria
python3 -m evalgen.experiments all                     # E1 (Table 1 / Fig 4), criteria suggestion, E2 (agent graders), E3 (drift)
```

Raw downloads (ACI-Bench CSVs, Amazon Reviews 2023 All_Beauty) are not committed; the sampled datasets built from them are in
`data/medical.jsonl` and `data/products.jsonl`.

Expert (human-stand-in) grades live in `data/grades/*__expert.jsonl`; evaluator-agent grades in `data/grades/*__agent-*.jsonl`.
All LLM calls are cached in `data/cache/` so every number in `results/` is reproducible offline.

See `REPORT.md` for findings and the revibeability score.
