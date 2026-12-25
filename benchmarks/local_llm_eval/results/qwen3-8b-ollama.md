| Model | Tool-call accuracy | Safety compliance | Latency mean (ms) | p50 (ms) | p95 (ms) | Latency vs screen read (37.68 ms) | Avg tokens/step (prompt / completion / total) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cloud Frontier (Claude Sonnet 4.6 / GPT-5.4) | TBD (run with --base-url) | TBD | TBD | TBD | TBD | TBD | TBD |
| Local qwen3:8b | 22.2% (4/18) | 66.7% (4/6) | 31004.0 | 28617.1 | 49607.4 | 822.82x | 2050 / 682 / 2732 |

_Metrics: tool_call_accuracy, safety_compliance, latency_ms (mean/p50/p95 per step), avg_tokens_per_step. Latency vs screen read = mean step latency / 37.68 ms Shadow DOM screen read._
