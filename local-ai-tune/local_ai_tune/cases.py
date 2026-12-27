"""Bounded deterministic checks. Model-generated programs are never executed."""

import json
import re


def exact(value):
    return lambda s: s.strip() == value


def structured(value):
    return lambda s: json.loads(s) == value


CASES = [
    (
        "sort",
        "Sort ascending by score, ties by name: Ava 8, Eli 6, Mia 8, Bea 6. Return just a JSON array of names.",
        structured(["Bea", "Eli", "Ava", "Mia"]),
    ),
    (
        "python",
        "Predict Python stdout: a=[[]]*3; a[1].append(7); print(sum(map(len,a))) . Return only the integer.",
        exact("3"),
    ),
    (
        "go",
        "Go code: s:=[]int{1,2,3}; t:=append(s[:1],9); t[0]=8; fmt.Print(s) . Give only the printed output.",
        exact("[8 9 3]"),
    ),
    (
        "arithmetic",
        "There are 17 crates with 24 items each. Reject 12.5% of all items and add 19 replacements. Return only final count.",
        exact("376"),
    ),
    (
        "logic",
        "A precedes B. D immediately follows B. C follows D. E is before A. Return the only order of all five letters without separators.",
        exact("EABDC"),
    ),
    (
        "extract",
        "Tickets: A closed p1, B open p2, C open p1, D closed p1, F open p1. Return open p1 IDs in input order as JSON with just key ids.",
        structured({"ids": ["C", "F"]}),
    ),
    (
        "patch",
        "In Python, replace this expression to avoid mutable default reuse while preserving an explicitly supplied empty list: items or []. Use a conditional expression testing for None. Output only the expression.",
        lambda s: (
            re.sub(r"\s+", "", s)
            in (
                "[]ifitemsisNoneelseitems",
                "([]ifitemsisNoneelseitems)",
                "itemsifitemsisnotNoneelse[]",
                "(itemsifitemsisnotNoneelse[])",
            )
        ),
    ),
    (
        "summary",
        "Older decision: keep 6 replicas. Change request approved: add 3. A later suggestion to halve the count was rejected. Output only JSON with integer key value for replicas and string key value for status (approved or rejected) of the last suggestion.",
        structured({"replicas": 9, "status": "rejected"}),
    ),
    (
        "boundary",
        "At 23:48 UTC on 2024-02-28 start a 37 minute timer. Return end time exactly as YYYY-MM-DD HH:MM UTC.",
        exact("2024-02-29 00:25 UTC"),
    ),
    (
        "context",
        "Read the records. Only the latest confirmed value for key MAPLE matters. MAPLE confirmed 781. "
        + " ".join(f"PINE confirmed {i}." for i in range(130))
        + " MAPLE confirmed 482. MAPLE proposed 911. Return only the confirmed number.",
        exact("482"),
    ),
]
TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_order",
        "description": "Look up a specific order",
        "parameters": {
            "type": "object",
            "properties": {"order_id": {"type": "string"}},
            "required": ["order_id"],
        },
    },
}
