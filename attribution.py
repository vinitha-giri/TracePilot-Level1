"""Exact two-factor decomposition of a change in accepted row counts.

Rows vary the input, columns vary the rule. Loss is positive, protection negative.
No assumption about factor names, value vocabulary, incident or sample size.
"""


def decompose(matrix):
    """Marginal ranges reflect order sensitivity, not statistical uncertainty."""
    if not (isinstance(matrix, (list, tuple)) and len(matrix) == 2 and
            all(isinstance(row, (list, tuple)) and len(row) == 2 for row in matrix) and
            all(type(n) is int and 0 <= n < 10**9 for row in matrix for n in row)):
        return dict(kind="insufficient", loss=None, loss_shapley=None,
                    interaction_loss=None, contributors=[], uncertainty="incomplete_or_invalid")
    (a, b), (c, d) = matrix
    # Each pair gives the marginal loss if that factor changes first or last.
    effects = {"input": [a-c, b-d], "filter": [a-b, c-d]}
    interaction = b+c-a-d
    shares = {k: (x+y)/2 for k, (x,y) in effects.items()}
    harmful = [k for k,v in effects.items() if min(v) >= 0 and max(v) > 0]
    protective = [k for k,v in effects.items() if max(v) <= 0 and min(v) < 0]
    reversing = [k for k,v in effects.items() if min(v) < 0 < max(v)]
    if reversing:
        kind = "ambiguous"
    elif interaction:
        kind = "interacting"
    elif len(harmful) == 2:
        kind = "multiple"
    elif harmful:
        kind = "single"
    elif protective:
        kind = "protective"
    else:
        kind = "zero_effect"
    return dict(kind=kind, loss=a-d, loss_shapley=shares, interaction_loss=interaction,
                interaction="additive" if not interaction else
                "excess_loss" if interaction > 0 else "attenuated_loss",
                marginal_losses=effects, order_ranges={k:sorted(v) for k,v in effects.items()},
                contributors=harmful, protective=protective, reversing=reversing,
                uncertainty="order_sensitive" if interaction else "order_invariant",
                statistical_interval=None, scope="conditional_filter_replay")
