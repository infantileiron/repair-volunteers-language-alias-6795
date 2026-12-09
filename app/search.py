import json

from app.domain.contracts import DEMOS
from app.domain.engine import evaluate
from app.domain.languages import distinct
from app.errors import BusinessError, Missing
from app.jsoncodec import dump, object_value
from app.policies import get
from app.postings import lookup
from app.releases import active, verify


def context_for(actor, current, query):
    context = {"actor": actor.name, "role": actor.role,
               "revision": current["revision"], "generation": current["generation"]}
    if "minute" in query:
        context["minute"] = query["minute"]
    return context


def execute(query, rows, policy, context, interpreted=None):
    query = object_value(query, "query")
    if sum(len(str(key)) for key in query) > 1500 or len(dump(query).encode("utf-8")) > 16000:
        raise BusinessError("Query exceeds its size limit")
    try:
        result = object_value(evaluate(query, rows, policy, context, interpreted), "result")
        items = result.get("items")
        if not isinstance(items, list) or any(not isinstance(item, dict) or
             not isinstance(item.get("id"), str) or not item["id"] for item in items):
            raise BusinessError("Invalid item list returned by search")
        dump(result)
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        raise BusinessError(str(error)[:300]) from error
    return result


def verified_rows(db, release, snapshots=None):
    """本次查询使用的发布快照：(档案正文列表, 对应的语言解释列表)。

    快照从存储载入时先校验 checksum 再解析；校验过的不可变内容按
    (generation, checksum) 缓存，命中时不再重复读取六万份档案。语言解释在
    载入时一次性算好，与检索、派班复核共用同一套规范化规则。
    """
    key = (release["generation"], release["checksum"])
    cached = snapshots.get(key) if snapshots is not None else None
    if cached is not None:
        return cached
    raw = verify(db, release)
    bodies = [json.loads(body) for _, _, body in raw]
    interpreted = [distinct(body.get("languages")) if body.get("kind") == "volunteer" else None
                   for body in bodies]
    snapshot = (bodies, interpreted)
    if snapshots is not None:
        snapshots.put(key, snapshot)
    return snapshot


def live_search(db, query, actor, snapshots=None):
    query = object_value(query, "query")
    current = active(db)
    if current is None:
        raise Missing("Publish a catalog before searching")
    bodies, interpreted = verified_rows(db, current, snapshots)
    policy = get(db, current["revision"])
    context = context_for(actor, current, query)
    label = query.get("text", "") or ""
    if isinstance(label, str):
        context["lexical_ids"] = lookup(db, current["generation"], label)
    result = execute(query, bodies, policy, context, interpreted)
    return {**result, "generation": current["generation"], "revision": current["revision"],
            "snapshot": current["checksum"]}


def validate_examples(rows, policy, actor, examples=None, current=None):
    current = current or {"revision": 0, "generation": 0}
    cases = examples if examples is not None else DEMOS
    if not isinstance(cases, (list, tuple)) or not 1 <= len(cases) <= 100:
        raise BusinessError("Supply 1–100 query examples")
    output = []
    for case in cases:
        if not isinstance(case, (list, tuple)) or len(case) != 2:
            raise BusinessError("Each example is [query, expected_top_id]")
        query, expected = case
        query = object_value(query, "example query")
        if expected is not None and not isinstance(expected, str):
            raise BusinessError("Expected item ID must be a string or null")
        result = execute(query, rows, policy, context_for(actor, current, query))
        actual = result["items"][0]["id"] if result["items"] else None
        output.append({"expected": expected, "actual": actual, "pass": actual == expected})
    return {"matched": sum(row["pass"] for row in output), "total": len(output), "cases": output}
