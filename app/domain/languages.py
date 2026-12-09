"""接待语言的统一解释。

义工档案里的语言是自由填写的：粤语可能记成 "cantonese"、"yue" 或 "粤语"，
也可能因多次同步在同一档案里重复出现。真实语言能力不应随写法或同步次数
改变，因此检索、派班申请与复核都通过这里的同一套规范化解释语言：

- canonical 把一种写法映射到稳定的规范名（未登记的写法归一化后保持原样，
  仍然按同一字符串去重）；
- distinct 把一份档案的语言列表解释为一个去重后的规范名集合。

列表里重复或互为别名的写法只算一门；真正多会一门接待语言的人，集合里才
会多一个元素。
"""

import re
import unicodedata

_SEPARATOR = re.compile(r"[\s\-_./]+")

_ALIASES = {
    "cantonese": ["cantonese", "yue", "yueyu", "粤语", "粵語", "广东话", "廣東話", "白话", "白話"],
    "mandarin": ["mandarin", "putonghua", "guoyu", "普通话", "普通話", "国语", "國語",
                 "汉语", "漢語", "中文", "华语", "華語"],
    "english": ["english", "英语", "英語", "英文"],
    "hakka": ["hakka", "客家话", "客家話", "客语", "客語"],
    "hokkien": ["hokkien", "minnan", "闽南语", "閩南語", "闽南话", "閩南話", "福建话", "福建話"],
    "shanghainese": ["shanghainese", "wu", "上海话", "上海話", "吴语", "吳語"],
    "sichuanese": ["sichuanese", "四川话", "四川話"],
    "japanese": ["japanese", "日语", "日語", "日文"],
    "korean": ["korean", "韩语", "韓語", "韩文", "韓文"],
    "spanish": ["spanish", "西班牙语", "西班牙語"],
    "french": ["french", "法语", "法語"],
    "german": ["german", "德语", "德語"],
    "portuguese": ["portuguese", "葡萄牙语", "葡萄牙語"],
    "arabic": ["arabic", "阿拉伯语", "阿拉伯語"],
    "hindi": ["hindi", "印地语", "印地語"],
    "tagalog": ["tagalog", "filipino", "菲律宾语", "菲律賓語"],
    "vietnamese": ["vietnamese", "越南语", "越南語"],
    "thai": ["thai", "泰语", "泰語"],
    "indonesian": ["indonesian", "印尼语", "印尼語"],
}


def _key(text):
    return _SEPARATOR.sub("", unicodedata.normalize("NFKC", text).casefold())


_CANONICAL = {_key(alias): name for name, aliases in _ALIASES.items() for alias in aliases}

_CACHE_LIMIT = 4096
_CANONICAL_CACHE = {}
_DISTINCT_CACHE = {}


def canonical(name):
    """一种语言写法的规范名；无法解释为非空字符串时返回 None。

    纯函数，按写法字符串做有界备忘：六万份档案里写法高度重复。
    """
    if not isinstance(name, str):
        return None
    try:
        return _CANONICAL_CACHE[name]
    except KeyError:
        pass
    key = _key(name)
    result = _CANONICAL.get(key, key) if key else None
    if len(_CANONICAL_CACHE) < _CACHE_LIMIT:
        _CANONICAL_CACHE[name] = result
    return result


def distinct(languages):
    """档案语言列表解释成的规范名集合；重复写法与同步重放不增加元素。"""
    if not isinstance(languages, (list, tuple)):
        return frozenset()
    if all(isinstance(item, str) for item in languages):
        key = languages if isinstance(languages, tuple) else tuple(languages)
        cached = _DISTINCT_CACHE.get(key)
        if cached is None:
            cached = frozenset(filter(None, (canonical(item) for item in languages)))
            if len(_DISTINCT_CACHE) < _CACHE_LIMIT:
                _DISTINCT_CACHE[key] = cached
        return cached
    return frozenset(filter(None, (canonical(item) for item in languages)))
