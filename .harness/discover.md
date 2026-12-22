# Discover 报告：todo-web（2026-12-21 试点）

扫描对象：本地副本 `github-todo-web/`，已复制到试点目录后扫描。无 git 历史（本地副本不是 git 仓库），热点分析不可用，如实标注，不编造。

## 事实清单

- 语言：JavaScript（CommonJS 后端 + 浏览器内联脚本），无 TypeScript、无构建步骤、无打包器。
- 规模：`index.html` 327 行（单文件前端，含内联 CSS/JS）；后端 6 个文件共 257 行（`api/todos.js` 66、`api/todos/[id].js` 75、`api/auth/` 四个共 116）。
- 入口：前端 `index.html`；后端 Vercel Functions 路由即文件路径：`POST /api/auth/register|login|logout|forgot-password`、`GET|POST /api/todos`、`PATCH|DELETE /api/todos/:id`。
- 依赖：仅 `@supabase/supabase-js ^2.0.0`（package.json 无 scripts、无 devDependencies）。本地未安装 node_modules，快传感器因此不能 `require` 后端模块，只能静态检查。
- 现有测试与 CI：无。无测试文件、无 CI 配置、无 lint 配置。此前只有人工/脚本式结构检查报告（Supabase 后端版测试报告，未连真实库）。
- 数据与密钥：Supabase 表 `todos`（id、user_id、content、done、priority、deadline、tags、repeat_rule、created_at、updated_at）；密钥只在 Vercel 环境变量，后端只读变量名；前端只调同域 `/api`，不含 Supabase 地址与密钥（标题与横幅文案里有 "Supabase" 字样，无配置）。
- 鉴权形状：待办接口先 `getUser` 核验 Bearer 会话，再按会话 `user_id` 过滤，不信任前端传来的 user_id；前端会话凭证存 localStorage。
- 已知未测：注册曾卡 Supabase 邮箱发送频率限制；主界面 CRUD 未在真实库上测过；真实注册/登录/跨设备/行级隔离均未实测。

## 原型判定

**API 服务 + 前端混合**（单文件静态前端 + 无状态函数后端 + 托管数据库）。不是纯前端（有鉴权与数据隔离逻辑），也不是完整后端服务（无自有进程、无迁移代码在仓库内）。

## 风险等级：中

理由：有真实用户数据与账号体系，鉴权或 user_id 隔离一旦写错就是越权读改他人数据（高）；但功能面小、无支付、无生产自动化写放大，爆炸半径限于待办数据本身。综合定中，鉴权与隔离相关变更单独按高风险走人工关卡。

## Agent 不许碰的范围

- Supabase 生产库与 Vercel 环境变量：不读、不写、不改表结构；建表 SQL 变更只能出草稿等人批。
- 任何密钥值：不读、不写、不打印；代码里只许出现变量名。
- 部署与推送：不 push GitHub、不部署 Vercel，发布永远 L3 人工。
- 鉴权逻辑的放宽方向：不许为了“修好登录”去掉 getUser 核验或 user_id 过滤；这类改动只能提议、不能自动合并。
- 前端直连数据库：不许把 Supabase 地址/密钥或 createClient 引进 index.html。

## 确定性够用、不用 agent 判断的部分

语法、JSON 合法性、路由文件存在性、响应形状、关键 DOM id、前端无密钥——全部进快传感器机械检查，不写散文。Agent 判断只用在：需求理解、跨文件改动设计、失败归因。
