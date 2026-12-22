-- note 列迁移草稿（2026-12-22 实验成果落仓库时随附）
-- ⚠️ 需用户本人在 Supabase 后台手工执行，agent 不执行（manifest forbidden：改表结构只能出草稿等人批）。
-- 执行前人工核对：todos 表当前列、note 列是否已存在、RLS 策略是否覆盖新列。
-- 加列前：备注功能不可用（备注不落库），但应用不崩——api 无备注时不写 note 列，
--         有备注写入失败会去掉 note 重试，其余字段照常保存。
-- 加列后：备注正常落库，无需改代码。
ALTER TABLE todos ADD COLUMN IF NOT EXISTS note text NOT NULL DEFAULT '';
-- 回滚草稿（人工评估数据影响后执行）：ALTER TABLE todos DROP COLUMN IF EXISTS note;
