# todo-web — Agent 地图

本文件是从 `.harness/manifest.yaml` 投影的地图，不是真源。冲突时以 manifest 为准。

## 这是什么

邮箱密码登录的待办小工具：单文件前端 `index.html` + Vercel Functions 后端 `api/` + Supabase 主库。
原型：API 服务 + 前端混合。风险等级：中（鉴权/隔离变更按高走人工关卡）。

## 先读什么（按顺序）

1. `.harness/manifest.yaml` — 类型、命令、风险、禁止项、验收线，唯一真源
2. `.harness/discover.md` — 扫描事实与未测项

## 怎么干活

1. 一次只做 `.harness/tasks/任务清单.json` 里的一条，只翻自己那条的 passes。
2. 改代码前先跑基线：`python3 .harness/sensors/fast-check.py`，基线不过不许动手。
3. 改完再跑快+慢传感器，必须全过；慢传感器是本地假 Supabase 契约，通过不等于生产已测，不许宣称云端已测。
4. 每次运行往 `.harness/ledger/` 记一条：请求参数、生效参数、两者 diff、实际打开的文件、传感器结果。
5. 失败先聚类，再决定加 guide、sensor 还是测试；不许只加散文。

## 绝对禁止

- 读/写 Supabase 生产库、改表结构（只能出草稿等人批）
- 读/写/打印任何密钥值；仓库只许出现变量名
- push GitHub、部署 Vercel（发布 L3 人工）
- 去掉 getUser 核验或 user_id 过滤，信任前端 user_id
- 前端引入 Supabase 地址/密钥/createClient 直连
- 改验收标准、rubric 关键错误、manifest 的 forbidden 与 risk_level

## 关键不变量

- 响应形状：GET {todos, stats:{total,done}}（?tag= 筛选，stats 按全部算）、POST/PATCH {todo}、DELETE {ok:true}；改形状先更新传感器与 manifest
- 优先级高/中/低、日期 YYYY-MM-DD 或空、标签 ≤5 个每 ≤8 字、重复四档、备注 note 字符串 ≤200 字旧数据默认空（note 列需人工迁移，见 guides/note列迁移草稿.sql；加列前备注不落库但应用不崩）
- 公共逻辑在多个 api 文件重复实现，改一处必须搜索同步全部副本
- 云端写失败不改本地缓存；会话过期回登录态，不拿旧缓存冒充云端
- 筛选/标签/搜索同时生效只过滤显示；统计按全部算。重复待办完成时生成下一条并推后到大于今天（月末截断）；逾期只标未完成且截止早于今天；删除只撤销最近一次并恢复原位置；编辑后为空不保存，添加空内容后端 400
- 前端状态存 localStorage（`todo-web-session-*`、`todo-web-cloud-cache-<user_id>`、`todo-web-bg`）；旧本地数据首次登录导入云端只弹一次。主界面 CRUD 未在真实库测过，本地全绿不等于云端可用，接口形状改动部署后需人工实测

## 验收

- 快传感器全过 + rubric 无关键错误，才算可提交评审
- 合并人批（L1）；鉴权相关变更人工必审；发布人批（L3）
- golden 任务与消融规则在 `.harness/evals/`；消融已跑（2026-12-22），guides 三份未证明边际收益已删除，结论见自验报告
