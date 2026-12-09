import threading
import unittest

from app.domain.contracts import POLICY
from app.domain.engine import evaluate, rank
from app.domain.languages import canonical, distinct
from app.domain.workflow import apply
from app.errors import Conflict
from tests.support import CatalogCase, PUBLISHER, VIEWER

DAY = "2026-12-12"
SLOT = {"day": DAY, "start": 555, "end": 630, "skills": {"puncture": 2}, "language": "cantonese"}
QUERY = {**SLOT, "limit": 20}


def volunteer(key, languages, skills=None, shifts=0):
    return {"id": key, "kind": "volunteer", "call_sign": key, "training": ["clinic-tooling"],
            "skills": skills or {"puncture": 3}, "languages": languages,
            "availability": {DAY: [[540, 720]]}, "shifts": shifts}


class InterpretationTests(unittest.TestCase):
    def test_canonical_aliases(self):
        for spelling in ("cantonese", "Cantonese", " yue ", "YUE", "yueyu",
                         "粤语", "粵語", "广东话", "廣東話", "白话"):
            self.assertEqual(canonical(spelling), "cantonese")
        for spelling in ("mandarin", "Putonghua", "普通话", "国语", "中文", "汉语"):
            self.assertEqual(canonical(spelling), "mandarin")
        self.assertEqual(canonical("Elvish"), "elvish")  # 未登记写法归一化后保持原样
        self.assertIsNone(canonical(""))
        self.assertIsNone(canonical("  "))
        self.assertIsNone(canonical(7))
        self.assertEqual(distinct("cantonese"), frozenset())  # 非列表字段不算语言能力

    def test_alias_spellings_describe_the_same_ability(self):
        records = [volunteer("v-yue", ["yue"]), volunteer("v-zh", ["粤语"]),
                   volunteer("v-case", ["Cantonese "]), volunteer("v-man", ["mandarin"])]
        for spelling in ("cantonese", "yue", "粤语"):
            result = evaluate({**SLOT, "language": spelling}, records, POLICY, {})
            self.assertEqual({item["id"] for item in result["items"]}, {"v-yue", "v-zh", "v-case"})
            self.assertEqual(result["metadata"]["excluded"], {"language": 1})

    def test_duplicate_spellings_count_once(self):
        repeated = volunteer("v-repeat", ["cantonese", "yue", "粤语", "Cantonese"])
        bilingual = volunteer("v-bilingual", ["mandarin", "cantonese"])
        items, _ = rank([repeated, bilingual], POLICY, SLOT)
        evidence = {item["id"]: item["evidence"] for item in items}
        self.assertEqual(evidence["v-repeat"]["languages"], 1)
        self.assertEqual(evidence["v-repeat"]["language_list"], ["cantonese"])
        self.assertEqual(evidence["v-bilingual"]["languages"], 2)
        self.assertEqual(evidence["v-bilingual"]["language_list"], ["cantonese", "mandarin"])
        self.assertEqual(items[0]["id"], "v-bilingual")  # 真正多一门语言才排前

    def test_resynced_record_keeps_the_same_ability(self):
        baseline = evaluate(SLOT, [volunteer("v-sync", ["cantonese"])], POLICY, {})["items"][0]
        for languages in (["cantonese", "yue"], ["cantonese", "yue", "粤语"],
                          ["yue", "粤语", "Cantonese", "cantonese"]):
            synced = evaluate(SLOT, [volunteer("v-sync", languages)], POLICY, {})["items"][0]
            self.assertEqual(synced, baseline)

    def test_one_more_reception_language_enters_the_list(self):
        slot = {**SLOT, "language": "mandarin"}
        crowd = [volunteer(f"v-{i:02d}", ["mandarin"]) for i in range(25)]
        polyglot = volunteer("v-polyglot", ["mandarin", "english"])
        alias_only = volunteer("v-alias", ["mandarin", "中文", "普通话"])
        records = [*crowd, polyglot, alias_only]
        items = evaluate({**slot, "limit": 20}, records, POLICY, {})["items"]
        ids = [item["id"] for item in items]
        self.assertEqual(len(ids), 20)
        self.assertEqual(ids[0], "v-polyglot")  # 多会一门接待语言，进入名单首位
        self.assertNotIn("v-alias", ids)  # 只有别名重复，不能挤进前二十
        evidence = {item["id"]: item["evidence"] for item in rank(records, POLICY, slot)[0]}
        self.assertEqual(evidence["v-alias"]["languages"], 1)
        self.assertEqual(evidence["v-polyglot"]["languages"], 2)

    def test_review_uses_the_same_language_count_as_search(self):
        # 名单首位提交派班复核时，不按另一种语言数退回
        record = volunteer("v-first", ["粤语"])
        for spelling in ("cantonese", "yue", "粤语"):
            slot = {**SLOT, "language": spelling}
            self.assertEqual([row["id"] for row in rank([record], POLICY, slot)[0]], ["v-first"])
            queued = apply("request-shift", {"volunteer_id": "v-first", "slot": slot},
                           [record], POLICY, {})["changes"][0]
            decided = apply("review-shift", {"id": queued["id"], "decision": "assigned", "reason": "核准"},
                            [record, queued], POLICY, {"role": "publisher"})["changes"][0]
            self.assertEqual(decided["status"], "assigned")


class SyncTests(CatalogCase):
    def setUp(self):
        super().setUp()
        self.records = [volunteer("v-a", ["cantonese"]),
                        volunteer("v-b", ["mandarin", "粤语"], shifts=1),
                        volunteer("v-c", ["mandarin"], shifts=2),
                        volunteer("v-d", ["yue", "english"], shifts=3)]
        self.rewritten = [volunteer("v-a", ["yue", "粤语"]),
                          volunteer("v-b", ["mandarin", "cantonese", "Cantonese"], shifts=1),
                          volunteer("v-c", ["中文", "普通话"], shifts=2),
                          volunteer("v-d", ["cantonese", "英语", "english"], shifts=3)]

    def publish(self, records, sequence, key, expected=0):
        events = [{"id": row["id"], "sequence": sequence, "record": row} for row in records]
        self.edit("ingest", {"events": events}, f"{key}-ingest")
        revision = self.edit("stage", {"policy": POLICY}, f"{key}-stage")["revision"]
        return self.edit("publish", {"expected_generation": expected, "revision": revision},
                         f"{key}-publish")["generation"]

    def test_sync_retries_and_alias_rewrites_keep_the_same_list(self):
        first = self.publish(self.records, 1, "sync-1")
        before = self.catalog.search(VIEWER, QUERY)
        retry = self.edit("ingest", {"events": [{"id": row["id"], "sequence": 1, "record": row}
                                                for row in self.records]}, "sync-retry")
        self.assertEqual(retry["accepted"], [])  # 重试同步不新增任何记录或语言项
        self.assertEqual(sorted(retry["duplicates"]), [row["id"] for row in self.records])
        second = self.publish(self.rewritten, 2, "sync-2", expected=first)
        self.assertNotEqual(second, first)
        after = self.catalog.search(VIEWER, QUERY)
        self.assertEqual(before["items"], after["items"])  # 写法与同步次数不改变名单
        self.assertEqual(before["metadata"], after["metadata"])
        self.assertEqual(after["items"][0]["id"], "v-b")
        self.assertEqual(after["items"][0]["evidence"]["language_list"], ["cantonese", "mandarin"])

    def test_rollback_restores_the_same_list_interpretation(self):
        first = self.publish(self.records, 1, "rb-1")
        before = self.catalog.search(VIEWER, QUERY)["items"]
        second = self.publish(self.rewritten, 2, "rb-2", expected=first)
        self.assertEqual(self.catalog.search(VIEWER, QUERY)["items"], before)
        rolled = self.edit("rollback", {"expected_generation": second, "target_generation": first},
                           "rb-3")["generation"]
        self.assertNotIn(rolled, (first, second))
        self.assertEqual(self.catalog.search(VIEWER, QUERY)["items"], before)
        replay = self.edit("ingest", {"events": [{"id": row["id"], "sequence": 2, "record": row}
                                                 for row in self.rewritten]}, "rb-4")
        self.assertEqual(replay["accepted"], [])
        self.assertEqual(sorted(replay["duplicates"]), [row["id"] for row in self.rewritten])
        self.assertEqual(self.catalog.search(VIEWER, QUERY)["items"], before)

    def test_search_detects_snapshot_divergence(self):
        self.publish(self.records, 1, "div-1")
        with self.catalog.store.transaction(write=True) as db:
            db.execute("UPDATE release_documents SET sequence=sequence+1")
        # 已校验并缓存的版本继续提供一致结果；存储损坏在新进程载入时被拒绝
        self.assertEqual(len(self.catalog.search(VIEWER, QUERY)["items"]), 3)
        from app.service import CatalogService
        with self.assertRaises(Conflict):
            CatalogService(self.database).search(VIEWER, QUERY)

    def test_concurrent_search_and_sync_retries(self):
        records = [volunteer(f"v-{i:03d}", languages, shifts=i % 5)
                   for i, languages in enumerate([
                       ["cantonese"], ["mandarin", "粤语"], ["yue", "english"], ["mandarin"]] * 50)]
        first = self.publish(records, 1, "cc-1")
        rewrites = {("cantonese",): ["yue", "粤语"],
                    ("mandarin", "粤语"): ["中文", "cantonese"],
                    ("yue", "english"): ["cantonese", "英语", "english"],
                    ("mandarin",): ["普通话", "中文"]}
        rewritten = [volunteer(row["id"], rewrites[tuple(row["languages"])], shifts=row["shifts"])
                     for row in records]
        second = self.publish(rewritten, 2, "cc-2", expected=first)
        expected_items = self.catalog.search(VIEWER, QUERY)["items"]
        events = [{"id": row["id"], "sequence": 2, "record": row} for row in rewritten]
        errors = []
        barrier = threading.Barrier(16)

        def guard(work):
            try:
                barrier.wait(10)
                work()
            except Exception as error:
                errors.append(error)

        def search_worker():
            for _ in range(5):
                if self.catalog.search(VIEWER, QUERY)["items"] != expected_items:
                    raise AssertionError("concurrent search returned a different list")

        def sync_worker(index):
            for round_ in range(5):
                key = "cc-shared" if index < 2 else f"cc-retry-{index}-{round_}"
                self.catalog.edit(PUBLISHER, "ingest", {"events": events}, key)

        threads = [threading.Thread(target=guard, args=(search_worker,)) for _ in range(8)]
        threads += [threading.Thread(target=guard, args=(lambda i=i: sync_worker(i),))
                    for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertFalse([thread for thread in threads if thread.is_alive()], "workers timed out")
        self.assertEqual(errors, [])
        retry = self.edit("ingest", {"events": events}, "cc-final-retry")
        self.assertEqual(retry["accepted"], [])  # 并发重试后同步仍不新增语言项
        rolled = self.edit("rollback", {"expected_generation": second, "target_generation": first},
                           "cc-rollback")["generation"]
        self.assertEqual(self.catalog.search(VIEWER, QUERY)["generation"], rolled)
        self.assertEqual(self.catalog.search(VIEWER, QUERY)["items"], expected_items)


if __name__ == "__main__":
    unittest.main()
