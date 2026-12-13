# Campaign planning agent

Requirements: Python 3.10+, `ffmpeg` and `ffprobe` on PATH, no pip packages. Provider: Gemini API (no search grounding).

```bash
export GEMINI_API_KEY=...   # or put it in .env at the repo root
# For multiple Gemini projects, use one key per project; quota/rate-limit
# responses rotate to another configured key.
export GEMINI_API_KEYS=key-from-project-1,key-from-project-2
# 1. rehearse on the 37 samples
python3 code/main.py --requests dataset/sample_marketing_requests.csv --out /tmp/sample.csv --traces code/traces_sample
python3 code/evaluation/main.py --gold dataset/sample_output.csv --output /tmp/sample.csv --traces code/traces_sample --out /tmp/sample_eval.md
# 2. scored run, then audit it
python3 code/main.py
python3 code/evaluation/main.py
```
Optional: `AGENT_MODEL`, `JUDGE_PROVIDER` (default `azure`), `JUDGE_MODEL`,
`GEMINI_THINKING` (default medium), `GEMINI_RPM` (default 4 per key).
`GEMINI_API_KEYS` accepts comma- or semicolon-separated keys and takes precedence over
`GEMINI_API_KEY` / `GOOGLE_API_KEY`. Calls rotate across configured keys; a key that
returns an authentication or quota error is skipped for that call. Keep keys in
environment variables or the local `.env`, never in source control.
The request throttle is per key, so four keys with the default setting allow up to
16 Gemini requests per minute in aggregate. Set `GEMINI_RPM` no higher than the
per-project RPM quota for the selected Gemini model.

The campaign agent stays on Gemini. By default, the evaluator judge uses Azure OpenAI GPT-4.1 mini;
set these values in the root `.env` (the deployment value is the Azure deployment name):

```env
JUDGE_PROVIDER=azure
AZURE_OPENAI_ENDPOINT=https://<your-resource>.services.ai.azure.com
AZURE_OPENAI_API_KEY=<your-azure-key>
AZURE_OPENAI_DEPLOYMENT=<your-gpt-4.1-mini-deployment>
```

The judge uses the Azure OpenAI v1 chat-completions route, which does not use a dated
API version. Use the Azure resource endpoint, not a project URL; a Foundry project URL
ending in `/api/projects/<project>` is also normalized to its resource root.
The judge sends one Azure request per evaluated case with a trace and output. `JUDGE_MODEL`
is only used if you explicitly set `JUDGE_PROVIDER=gemini`. The usage report records Azure judge tokens; to
estimate its cost, optionally set `AZURE_INPUT_PRICE_PER_MILLION` and
`AZURE_OUTPUT_PRICE_PER_MILLION` using the rates for your Azure deployment. If Azure reports
cached input tokens, also set `AZURE_CACHED_INPUT_PRICE_PER_MILLION`; otherwise the Azure
cost estimate is marked incomplete rather than assuming a rate.

## Design
- `data.py` retrieves only records published by `as_of`.
- `agent.py` runs a tool-using model per case. It reads the brief, records, comparisons and creatives, turns constraints stated in words into a justified allocator policy, and writes the explanation.
- `solver.py` does all allocation. With an empty policy it reproduces the allocations in all 37 worked plans.
- Comparisons: completed tests are retrieved with arm-level outcomes and referenced by id; proposed tests must state arms, variables and a decision rule, and are costed in code.
- `evaluation/main.py` recomputes limits from SQLite independently, checks cutoff, caps, budget and the trace, then asks a second model to judge claims.

## Limits
Video is sampled as frames; audio is not analysed. Model output is nondeterministic; responses are cached in `code/.cache`, so delete it for a fresh run.
