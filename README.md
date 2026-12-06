# EvalAGenT

EvalAGenT runs two versions of the EvalGen revibe from CS 269.

| Route | Workflow |
| --- | --- |
| [/control](http://localhost:8765/control) | Evaluate archived pipeline outputs with the original Infer, Manual and Grade First workflows. Give grades yourself or ask the evaluator agent. Product descriptions pass through the new delivery rule before display, assertion execution and grading. |
| [/experiment](http://localhost:8765/experiment) | Supply good and bad example papers. The model learns a rubric once and grades new papers against those fixed criteria. |

The delivery rule removed editorial footnotes from all eight previously flagged products. After review, the good rate rose from 92/100 to 100/100 under the historical rubric. The all-good delivered set supports a false-failure rate. Measuring coverage and alignment requires some bad outputs. [Control results and reproduction commands](results/control/README.md)

## Run locally with OpenAI

Install Python 3.11 or newer and the Codex CLI. Run `codex login status` to check for an existing login, or `codex login` to sign in. Both versions use GPT‑6.2 Sol by default through `codex exec`. When Codex is signed in with ChatGPT, these calls use your Codex allowance with that account. Paper text used for rubric induction and grading is sent to OpenAI. [Codex authentication](https://learn.chatgpt.com/docs/auth?surface=cli)

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m evalgen.server
```

Open either route in the table. The default control dataset is the 100 archived Haiku product descriptions. Add `--pipeline medical` for the 84 medical outputs. Use `--model codex/gpt-6.1-terra` or `--model codex/gpt-6-luna` to select a different OpenAI model your account can access. Use `--synth-model` and `--grader-model` to choose them independently. [Codex model IDs](https://learn.chatgpt.com/docs/models)

To generate a fresh five-item product batch with OpenAI, run `python3 -m evalgen.pipeline product --model codex/gpt-6.2-sol --control --limit 5`, then launch the server with `--gen codex/gpt-6.2-sol`. Control generation saves both raw and delivered text under `data/outputs/control/`. The published study always reads the frozen first-pass corpus.

The paper experiment accepts pasted text, TXT, Markdown and text PDFs. Long papers are read in sections and summarized for the model's context window. Both good and bad examples contribute to rubric induction. The browser saves the inferred criteria, their provenance and fingerprints of the examples. The next grading call receives the fixed tests and the new paper. It returns a verdict and a reason per criterion. A failed criterion makes the overall grade bad. The control's grades live separately in a local session file.

“Load sample abstracts” supplies four synthetic calibration abstracts and one unseen paper. In a live check, Qwen rejected both unseen abstracts, getting one of the two labels right. It invented a longitudinal follow-up requirement and missed evidence in the stronger paper. This is a functional example of the risk the experiment studies. The sample is too small to estimate accuracy on research papers. [Example texts](ui/sample-papers.json) · [Recorded rubric and judgments](results/experiment/smoke.json)

Run `python3 -m evalgen.papers` to repeat the sample experiment, including both unseen abstracts, and print the rubric and criterion-level judgments as JSON.

To use Qwen on your own machine, install Ollama, start `ollama serve`, pull `qwen2.5:3b`, and start the app with `--local-model qwen2.5:3b`. Use `--model ollama/qwen2.5:3b` with the paper CLI. For the historical Claude backend, pass `--synth-model opus --grader-model haiku` with a working Claude Code login.

## Deploy on Vercel

Commit and push the deployment changes, then import `schirica7/cs269-hackathon` as a new Vercel project. Use the repository root, the Flask preset, and the project name `evalagent` if available. Add the variables below to **Production** before deploying. Choose **Preview** too if you want working preview deployments. [Import a Git repository](https://vercel.com/docs/git) · [Configure environment variables](https://vercel.com/docs/environment-variables)

| Variable | Value |
| --- | --- |
| `OPENAI_API_KEY` | An OpenAI API project key with billing and access to the selected model. Hosted calls use the Responses API. |
| `EVALAGENT_ACCESS_CODE` | A strong shared code for the people who should use the site. The browser prompt uses the username `evalagent`. |
| `OPENAI_MODEL` | Optional model ID. The default is `gpt-6.2-sol`. |

Choose **Deploy**, then open `/control` and `/experiment` on the assigned domain. Changes to environment variables apply to new deployments. The app serves both routes from `app.py`. The hosted control uses the archived product corpus and batches model assertions, with grades and results saved in the browser tab. The local control also supports Python assertions and the archived medical pipeline. Hosted PDFs can be up to 4 MB. The Qwen study and its data are available in the repository. [Study writeup](results/control/README.md) · [Vercel Flask runtime](https://vercel.com/docs/frameworks/backend/flask)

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
