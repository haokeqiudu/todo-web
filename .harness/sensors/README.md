# 传感器说明

- `fast-check.py`：确定性快检查，Python 标准库、无网络，秒级。用 Python 不用 JS 是故障注入逼出来的：package.json 写坏时 Node 拒绝启动 JS 传感器，连 FAIL 都报不出来；传感器运行时必须独立于被测组件配置。覆盖 package.json 合法性与脚本引用、6 个 API 路由的存在/语法/导出形状/响应形状/鉴权守卫/user_id 隔离、index.html 关键 DOM id/内联脚本语法/同域 /api/无直连配置/无硬编码密钥形状。
- `slow-check.py`：契约/集成占位。需要 Supabase 测试库与测试账号，试点边界内跑不了，报 SKIP 不是通过。补齐后实现注册/登录/CRUD/越权隔离/会话过期五组断言。
- 已知盲区：快传感器是静态形状检查，抓不到逻辑错误（如排序写反、重复日期推算错位、标签去重失效）；这类要靠 golden 任务的验收步骤与慢传感器，当前未覆盖，如实标注。
- `manifest-check.py`（v0.1 新增，已接入 fast-check，也可单独跑）：按 `.harness/manifest.schema.json`（schema_version 1）校验 manifest.yaml 的必填字段、类型、枚举（archetype/risk_level）、forbidden/invariants 非空、验收线与账本开关。标准库无 YAML 解析器，内置受限子集解析（缩进映射+标量列表），不支持的构造直接 FAIL 不静默误读；manifest 格式不变、仍是唯一真源。
- `behavior-check.py`（v0.1 新增，已接入 fast-check，也可单独跑）：行为传感器。从 index.html 与 api 源码抽取纯函数原文（parseTags、priorityRank、addDays/addMonths/nextRepeatDate、toLocal/fromLocal、两处 api parseTags）与归一表达式原文（priority/repeat_rule/deadline），拼 Node 脚本在 /tmp 执行断言，不改组件代码；抽取失败直接 FAIL。覆盖去重、截断、上限、非法优先级归中、跨月/闰年/月末钳制、重复推进、往返映射。2026-12-22 实验一轮后：数组入参 parseTags 与字符串入参同归一、deadline 验日历合法性（非法归 null），均已断言锁定并修复组件。
- v0.1 后盲区更新：静态检查抓不到逻辑错误的缺口已由行为传感器部分补上（纯逻辑层）；排序渲染、DOM 交互、真实 CRUD/隔离仍未覆盖，靠慢传感器与 golden 验收，当前仍缺。
- `perf-check.py`（2026-12-22 场景实验新增，未接入 fast-check）：本地性能原型，文件体积预算判 FAIL，纯函数 Node 基准只报告不判 FAIL（机器差异大）。不测网络/渲染/冷启动。
- 安全场景实验修正：鉴权守卫检查改为查调用点 `await getUser(req)`（原查子串被函数定义满足）；不信任前端 user_id 覆盖 body/query/params/headers。
