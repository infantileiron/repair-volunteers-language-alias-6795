# 补轮公益社·自行车补胎义工荐班

公益自行车补胎班按课堂培训、技能、沟通语言和当前可用时段推荐义工，派班复核与取消记录可追溯。

## 本地运行

运行环境为 Python 3.11.2。只使用标准库，SQLite 以 WAL 模式保存状态。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app deltas --limit 4
python3 -m app --actor demo-viewer --role viewer search examples/query.json
python3 -m app --actor demo-viewer --role viewer search examples/dirty-query.json
python3 -m app operate examples/operation.json --key sample-operation
python3 -m unittest
```

正常样例首条结果为 `vol-qin`。异常样例命令报告结构化输入错误。

## 业务流程

- 08:10 更新周末补胎班的需要与方言协助
- 08:25 读取培训和可用时段推荐前三位
- 08:30 编辑给第一候选人建立待审派班
- 08:45 发布员复核，锁定该义工重叠时段
- 09:00 接到取消后撤销派班，回看重新计算的候选名单

## 语言能力解释

- 粤语、cantonese、yue 等写法归一为同一门接待语言（见 `app/domain/languages.py` 的别名表）；未登记的写法按归一化字符串去重。
- 同一档案里重复或互为别名的语言项只算一门，同步重放与写法变化不改变能力解释；真正多会一门接待语言的人才会提高语言分。
- 检索、派班申请与复核共用同一份解释：名单首位送审不会因另一种语言数被退回。
- 已发布快照按 (generation, checksum) 缓存解析结果与语言解释；快照从存储载入时先校验 checksum。六万份档案下前二十名查询低于 300 毫秒，设 `CATALOG_BENCH=1 python3 -m unittest tests.test_performance` 可复现基准。

## HTTP 服务

设置三个不同的 CATALOG_*_TOKEN 后运行 `python3 -m app serve --seed`。使用 Docker 时，也可运行 `docker compose up --build`。默认绑定同机的 8000 端口。

可用接口见 [HTTP 字段](docs/http.md)，上线与回滚规则见 [变更发布](docs/releases.md)。
