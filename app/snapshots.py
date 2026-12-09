"""已发布快照的进程内解析缓存。

发布内容不可变：(generation, checksum) 唯一确定一份档案集合，因此解析结果
可以跨查询、跨线程复用。回滚会发布新的 generation，不会与旧条目冲突；
同一 checksum 的内容解释出来的名单必然相同。每次查询仍会用原始存储重新
校验 checksum，缓存只省去重复解析，不替代完整性校验。
"""

from collections import OrderedDict
from threading import Lock


class SnapshotCache:
    def __init__(self, capacity=8):
        self._entries = OrderedDict()
        self._lock = Lock()
        self._capacity = capacity

    def get(self, key):
        with self._lock:
            rows = self._entries.get(key)
            if rows is not None:
                self._entries.move_to_end(key)
            return rows

    def put(self, key, rows):
        with self._lock:
            self._entries[key] = rows
            self._entries.move_to_end(key)
            while len(self._entries) > self._capacity:
                self._entries.popitem(last=False)
