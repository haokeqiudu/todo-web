#!/usr/bin/env python3
# todo-web 慢传感器占位：契约/集成需要 Supabase 测试库与测试账号，
# 试点边界不碰生产库、不读密钥，只探测前置条件并如实报 SKIP，不是通过证据。
# 补齐后实现：注册/登录/CRUD/越权隔离/会话过期五组契约断言。
# 用法：python3 .harness/sensors/slow-check.py [--strict]
import os
import sys

strict = "--strict" in sys.argv
missing = [n for n in ["SUPABASE_URL", "SUPABASE_ANON_KEY"] if not os.environ.get(n)]  # 只查名，不打印值
if missing:
    print("SKIP 慢传感器（契约/集成）：缺测试环境变量 " + ", ".join(missing) +
          "（且按试点边界不读生产密钥）；真实注册/登录/CRUD/行级隔离未测，不许宣称通过。")
else:
    print("SKIP 慢传感器：环境变量名存在，但契约断言尚未实现（占位），不许宣称通过。")
sys.exit(1 if strict else 0)
