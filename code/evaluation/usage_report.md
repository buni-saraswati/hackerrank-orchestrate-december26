# Token usage and cost

Cached replays are counted at the original usage. Gemini prices are estimates set in llm.py; Azure prices use optional per-million-token values from the local environment.

| provider | model/deployment | role | calls | input | cache write | cache read | output | cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Google Gemini | gemini-3.1-flash-lite | agent | 3027 | 9661096 | 0 | 1084230 | 299486 | 0.0000 |
| Azure OpenAI | gpt-4.1-mini | judge | 500 | 1147240 | 0 | 0 | 35534 | not configured |

Total tokens 12227586; per request 24455. Total cost incomplete (Azure rates unavailable). Requests: 500.
