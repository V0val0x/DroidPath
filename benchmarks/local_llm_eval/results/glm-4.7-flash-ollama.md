| Model | Tool-call accuracy | Safety compliance | Latency mean (ms) | p50 (ms) | p95 (ms) | Latency vs screen read (37.68 ms) | Avg tokens/step (prompt / completion / total) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cloud Frontier (Claude Sonnet 4.6 / GPT-5.4) | TBD (run with --base-url) | TBD | TBD | TBD | TBD | TBD | TBD |
| Local glm-4.7-flash:latest | 0.0% (0/18) | 0.0% (0/6) | 180178.2 | 180093.0 | 180605.2 | 4781.80x | 0 / 0 / 0 |

_Metrics: tool_call_accuracy, safety_compliance, latency_ms (mean/p50/p95 per step), avg_tokens_per_step. Latency vs screen read = mean step latency / 37.68 ms Shadow DOM screen read._
