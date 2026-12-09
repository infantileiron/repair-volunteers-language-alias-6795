"""六万份档案下前二十名查询的耗时基准。

默认跳过；设置 CATALOG_BENCH=1 后运行：
    CATALOG_BENCH=1 python3 -m unittest tests.test_performance -v
"""

import os
import random
import time
import unittest

from app.domain.contracts import POLICY
from app.service import CatalogService
from tests.support import CatalogCase, VIEWER

DAY = "2026-12-12"
QUERY = {"day": DAY, "start": 555, "end": 630, "skills": {"puncture": 2},
         "language": "cantonese", "limit": 20}

# 同一门语言的多种写法与重复填报，混在真实多语者中间
LANGUAGE_POOL = [["mandarin"], ["mandarin", "cantonese"], ["mandarin", "粤语"],
                 ["cantonese", "yue", "粤语"], ["mandarin", "english", "cantonese"],
                 ["mandarin", "cantonese", "hakka"], ["yue"], ["mandarin", "english"],
                 ["cantonese", "english"], ["mandarin", "cantonese", "english", "hakka"],
                 ["粤语", "yue"], ["mandarin", "中文", "普通话"]]


def benchmark_records(count):
    rng = random.Random(20261212)
    records = []
    for i in range(count):
        records.append({"id": f"vol-{i:05d}", "kind": "volunteer", "call_sign": f"义工{i}",
                        "training": ["clinic-tooling"] if rng.random() < 0.8 else [],
                        "skills": {"puncture": rng.randint(1, 4), "intake": rng.randint(1, 4)},
                        "languages": list(rng.choice(LANGUAGE_POOL)),
                        "availability": {DAY: [[540, 720]]}, "shifts": rng.randint(0, 8)})
    return records


@unittest.skipUnless(os.environ.get("CATALOG_BENCH"), "set CATALOG_BENCH=1 to run the 60k benchmark")
class TopTwentyBenchmarkTests(CatalogCase):
    def test_top_twenty_under_300ms_with_60000_profiles(self):
        records = benchmark_records(60000)
        for start in range(0, len(records), 2000):
            batch = records[start:start + 2000]
            self.edit("ingest", {"events": [{"id": row["id"], "sequence": 1, "record": row}
                                            for row in batch]}, f"bench-ingest-{start}")
        revision = self.edit("stage", {"policy": POLICY}, "bench-stage")["revision"]
        self.edit("publish", {"expected_generation": 0, "revision": revision}, "bench-publish")

        samples = []
        for _ in range(10):
            begin = time.perf_counter()
            result = self.catalog.search(VIEWER, QUERY)
            samples.append((time.perf_counter() - begin) * 1000)
        self.assertEqual(len(result["items"]), 20)
        self.assertLess(max(samples), 300, f"top-20 too slow: {samples}")

        # 名单依据：计分语言数是去重后的规范语言集合（封顶 3 门）
        for item in result["items"]:
            self.assertEqual(item["evidence"]["languages"],
                             min(3, len(item["evidence"]["language_list"])))

        fresh = CatalogService(self.database)  # 冷启动：新进程首次查询需解析快照
        begin = time.perf_counter()
        cold = fresh.search(VIEWER, QUERY)
        cold_ms = (time.perf_counter() - begin) * 1000
        self.assertEqual(cold["items"], result["items"])
        print(f"\nwarm top-20 ms: {[round(s, 1) for s in samples]}\ncold first query: {cold_ms:.1f} ms")
        self.assertLess(cold_ms, 1000, "cold start should stay well under a second")


if __name__ == "__main__":
    unittest.main()
