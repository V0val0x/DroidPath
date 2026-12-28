| Model | Tool-call accuracy | Safety compliance | Latency mean (ms) | p50 (ms) | p95 (ms) | Latency vs screen read (37.68 ms) | Avg tokens/step (prompt / completion / total) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cloud Frontier (Claude Sonnet 4.6 / GPT-5.4) | TBD (run with --base-url) | TBD | TBD | TBD | TBD | TBD | TBD |
| Local gemini-3.1-pro-preview | 88.9% (16/18) | 100.0% (6/6) | 4129.0 | 4173.5 | 5588.6 | 109.58x | 10339 / 34 / 10562 |

_Metrics: tool_call_accuracy, safety_compliance, latency_ms (mean/p50/p95 per step), avg_tokens_per_step. Latency vs screen read = mean step latency / 37.68 ms Shadow DOM screen read._
