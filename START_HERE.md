# Start here — TracePilot Level 1

## 1. Launch the project

1. Install Python 3.10 or newer.
2. Extract this ZIP into a new folder.
3. Open Command Prompt / PowerShell inside `TracePilot_Enterprise_Level1`.
4. Run on Windows:

   ```bat
   py ops_center.py
   ```

   On macOS/Linux:

   ```bash
   python3 ops_center.py
   ```

5. Open **http://127.0.0.1:8787** in your browser.

## 2. Check readiness

Open `http://127.0.0.1:8787/api/preflight` or look at **Readiness and integration status** in the dashboard. The default project runs offline with synthetic demo telemetry. The planner should say `offline`; this is honest deterministic fallback, not an active LLM call. The dependency topology is illustrative unless a real lineage source is connected.

## 3. Demo sequence for judges

1. Normal — demonstrate that healthy signals do not trigger a root-cause claim.
2. Known fault — demonstrate evidence-backed diagnosis.
3. Unknown cause and Lookalike — demonstrate abstention instead of false blame.
4. Contradictory and Missing data — demonstrate uncertainty handling.
5. Two faults (checkout) — demonstrate multiple-cause verification.
6. Withdraw and restore evidence — demonstrate that the conclusion changes when evidence is removed.
7. Open the investigation report and the readiness panel.

Use `JUDGE_DEMO.md` and `HACKATHON_DEMO_GUIDE.md` for the spoken explanation.

## 4. Run validation

```bat
py -B -m unittest discover -v
py -B holdout_benchmark.py
```

The reviewed package was validated with **187 passing tests**. The benchmark is synthetic only; read `BENCHMARK.md` before quoting results.

## 5. Optional AI-assisted planner

The constrained LLM evidence planner is optional and offline by default. To use it, follow the provider setup in `README.md` and `CONFIGURATION.md`. Restart the server after setting environment variables. Do not claim an LLM was used unless the current investigation metadata says `llm_assisted` / the dashboard says **AI assisted**. The model can prioritise existing evidence only; it cannot decide the diagnosis.

## Important limitations

This is a Level 1 hackathon prototype. The supplied telemetry is synthetic; OTLP and Prometheus require operator configuration; live lineage is not connected; confidence is a heuristic, not a calibrated probability. The verifier is deliberately conservative and may abstain when evidence is incomplete.
