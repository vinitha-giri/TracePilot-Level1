# Performance

One run of perf_benchmark.py, in-process, excluding HTTP. Indicative only; says nothing about production scale.

```json
{
 "machine": "Linux-6.18.44-fc-v4990-x86_64-with-glibc2.39",
 "python": "3.12.3",
 "cpus": 1,
 "200_investigations_20_threads_ms": 92.4,
 "parse_max_otlp_payload_ms": 7.8,
 "300_persisted_runs_ms": 512.6,
 "list_history_of_300_ms": 1.1
}
```
