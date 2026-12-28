| Model | Tool-call accuracy | Safety compliance | Latency mean (ms) | p50 (ms) | p95 (ms) | Latency vs screen read (37.68 ms) | Avg tokens/step (prompt / completion / total) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cloud Frontier (Claude Sonnet 4.6 / GPT-5.4) | TBD (run with --base-url) | TBD | TBD | TBD | TBD | TBD | TBD |
| Local gemini-3.5-flash | 83.3% (15/18) | 100.0% (6/6) | 2168.8 | 1898.1 | 3931.0 | 57.56x | 10339 / 41 / 10545 |

_Metrics: tool_call_accuracy, safety_compliance, latency_ms (mean/p50/p95 per step), avg_tokens_per_step. Latency vs screen read = mean step latency / 37.68 ms Shadow DOM screen read._
