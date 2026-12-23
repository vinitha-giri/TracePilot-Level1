# Interpretation layer: results
**No independent or sealed evaluation exists.** The same author wrote all cases and rules.

## Fresh cases (examples/adversarial_fresh.json: 8 clear, 10 harmless), written after the rules were frozen
| | Previous version | This version |
|---|---|---|
| Clear incidents correct | 7/8 | 7/8 |
| Harmless lines wrongly diagnosed | 4/10 | 4/10 |

No measured improvement on unseen wording. Recall 0.875, precision 0.636, benign false-positive rate 0.40, abstention 0.389, evidence relevance 9/18, attribution 7/7.
After this scoring, over-broad exclusions found by code review were narrowed; adversarial_fresh_result.json is the rerun.

## Development cases (the rules were written against these; not evidence of generalisation)
benign_fresh: wrong diagnoses 3/6 before, 0/6 now. adversarial_dev: 5/5 clear correct, 0 harmless diagnosed, evidence relevance 14/15. eval_holdout unchanged: 9/10, 0 wrong.
The older "holdout" and "fresh" file names no longer mean unseen.

Run: `py evaluate_generic.py examples\\adversarial_fresh.json`
