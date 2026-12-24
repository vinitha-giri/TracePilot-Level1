"""Time-valid lineage and evidence for changes in output yield."""
from bisect import bisect_right
from collections import defaultdict, deque
from datetime import datetime
from fractions import Fraction
from itertools import groupby
import re


def utc(s):
    if not isinstance(s,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:[.]\d{1,6})?(?:Z|[+]00:00)",s):
        raise ValueError("Expected a normalized UTC timestamp")
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Expected a UTC offset")
    return dt.timestamp()


def paths(edges,target):
    """Return one shortest upstream path per component, even in cyclic graphs."""
    found={target:[]}
    incoming={}
    for e in edges:
        incoming.setdefault(e.get("downstream"),[]).append(e)
    queue=deque([target])
    while queue:
        curr=queue.popleft()
        for edge in incoming.get(curr,()):
            node=edge["component"]
            if edge.get("downstream")==curr and node not in found:
                found[node]=[edge]+found[curr]
                queue.append(node)
    return found


class Lineage:
    """One snapshot per interval between edge changes. Observations arrive in time order."""

    def __init__(self, edges, target):
        self.target = target
        self.windows = [(utc(e["at"]), utc(e["valid_until"]) if "valid_until" in e else float("inf"), e)
                        for e in edges]
        self.boundaries = sorted({t for start, end, _ in self.windows for t in (start, end)})
        self.interval = None

    def at(self, when):
        index = bisect_right(self.boundaries, when)
        if self.interval != index:
            edges = [e for start, end, e in self.windows if start <= when < end]
            self.snapshot = edges, paths(edges, self.target)
            self.interval = index
        return self.snapshot

    def linked(self, row):
        return row["component"] in self.at(utc(row["at"]))[1]

    def baseline_path(self, good, run):
        """A path with evidence of continuity from the baseline through the event."""
        edges, upstream = self.at(utc(run["at"]))
        node = run["component"]
        start = utc(good["at"])
        path = upstream.get(node)
        if path is None or all(utc(e["at"]) <= start for e in path):
            return path
        # A newly connected shortcut can obscure a longer, continuous route.
        return paths((e for e in edges if utc(e["at"]) <= start), self.target).get(node)


def publications(records, key):
    """Collapse only adjacent identical field sets, retaining the transition's first ID."""
    history = []
    for _, group in groupby(records, key=lambda r: utc(r["at"])):
        first = next(group)
        values = set(first[key])
        if any(set(r[key]) != values for r in group):
            return []  # incompatible versions at the same instant
        if not history or values != set(history[-1][key]):
            history.append(first)
    return history


def throughput(runs, last):
    """Compare positive output with a per-batch expectation or stable pre-incident yield.

    Equal observed yields establish a descriptive reference, never a cause. There is
    no fixed percentage cutoff. A single earlier run cannot establish stability.
    """
    history = defaultdict(list)
    observed = {}
    stable = {}
    for r in runs:
        if not r.get("outcome"):
            continue
        rows = history[r["component"]]
        count, actual = r.get("rows_in"), r.get("rows_out")
        usable = r["outcome"] == "success" and count and actual
        if utc(r["at"]) <= last:
            if usable:
                rows.append(r)
            else:
                rows.clear()
            continue
        if not usable:
            continue
        refs = [r]
        expectation = r.get("expected_rows_out")
        basis = "declared"
        if expectation is None:
            basis = "historical_yield"
            if len(rows) >= 2:
                node = r["component"]
                if node not in stable:
                    yields = {Fraction(h["rows_out"], h["rows_in"]) for h in rows}
                    distinct = len({utc(h["at"]) for h in rows}) == len(rows)
                    stable[node] = yields.pop() if len(yields) == 1 and distinct else None
                if stable[node] is not None:
                    expectation = count * stable[node]
                    # Cite two corroborating examples. All eligible yields must agree.
                    refs.extend([rows[0], rows[-1]])
        if expectation is None:
            if actual >= count and (not rows or actual >= rows[-1]["rows_out"]):
                continue
            kind, basis = "uncertain", "missing_baseline"
        elif actual < expectation:
            kind = "partial_loss"
        elif rows and count < rows[-1]["rows_in"] and actual < rows[-1]["rows_out"] and (
                actual * rows[-1]["rows_in"] == rows[-1]["rows_out"] * count):
            kind = "lower_input"
            if basis == "declared":
                refs.append(rows[-1])
        else:
            continue
        observed[r["id"]] = dict(kind=kind, basis=basis, component=r["component"], at=r["at"],
                                 rows_in=count, rows_out=actual,
                                 expected=float(expectation) if expectation is not None else None,
                                 evidence_ids=[x["id"] for x in refs])
    return observed
