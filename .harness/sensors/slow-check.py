#!/usr/bin/env python3
# todo-web 慢传感器：本地假 Supabase 契约测试（地基轮 2026-12-22）。
# 内存假库模拟 auth + todos 表 + RLS 语义，真实加载 api/ 处理器跑五组契约：
# 注册 / 登录 / CRUD / 越权隔离 / 会话过期。不碰生产库、不读真实密钥（环境变量为假值）。
#
# 假库与真实 Supabase 的差异（契约通过不等于生产通过）：
# - 不发真实邮件：邮箱确认只模拟 needsConfirmation 形状，邮件到达/链接有效性未测。
# - 密码哈希、JWT 签名/刷新、限流阈值均为内存模拟，真实阈值与错误文案可能不同；
#   错误翻译按已知文案变体断言，Supabase 改文案时需同步。
# - RLS 模拟：service-role 客户端绕过行级策略（与真实一致），隔离靠处理器的
#   user_id 过滤；真实库 RLS 策略本身是否正确配置，本传感器测不到。
# - note 列默认模拟“未迁移”状态验防回归，再切到“已迁移”验落库。
# 用法：python3 .harness/sensors/slow-check.py [--strict]
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RUNNER = r"""
const Module = require('module');
const path = require('path');
const ROOT = process.argv[2];
const state = { users: [], sessions: {}, todos: [], seq: 0, confirmRequired: false, rateLimit: new Set(), noteColumn: false };
function newId(p) { return p + '-' + (++state.seq); }
function issueSession(user, ttlSec) {
  const token = 'tok-' + newId('s');
  state.sessions[token] = { userId: user.id, exp: Date.now() + (ttlSec || 3600) * 1000 };
  return { access_token: token, refresh_token: 'ref-' + token, expires_in: ttlSec || 3600 };
}
function authApi() {
  return {
    async signUp({ email, password }) {
      if (state.rateLimit.has(email)) return { data: {}, error: { message: 'over_email_send_rate_limit' } };
      if (state.users.some(u => u.email === email)) return { data: {}, error: { message: 'User already registered' } };
      if (!password || password.length < 6) return { data: {}, error: { message: 'Password should be at least 6 characters' } };
      const user = { id: newId('user'), email, password, confirmed: !state.confirmRequired };
      state.users.push(user);
      return { data: { user: { id: user.id, email }, session: user.confirmed ? issueSession(user) : null }, error: null };
    },
    async signInWithPassword({ email, password }) {
      if (state.rateLimit.has(email)) return { data: {}, error: { message: 'Email rate limit exceeded' } };
      const user = state.users.find(u => u.email === email);
      if (!user || user.password !== password) return { data: {}, error: { message: 'Invalid login credentials' } };
      if (!user.confirmed) return { data: {}, error: { message: 'Email not confirmed' } };
      return { data: { user: { id: user.id, email }, session: issueSession(user) }, error: null };
    },
    async getUser(token) {
      const s = state.sessions[token];
      if (!s || s.exp <= Date.now()) return { data: { user: null }, error: { message: 'invalid JWT' } };
      const user = state.users.find(u => u.id === s.userId);
      return { data: { user: { id: user.id, email: user.email } }, error: null };
    },
    async resetPasswordForEmail(email) {
      if (state.rateLimit.has(email)) return { error: { message: 'over_email_send_rate_limit' } };
      return { error: null };
    },
  };
}
function query(table) {
  const q = { op: 'select', filters: [], rows: null, patch: null, single: false };
  const exec = () => {
    let rows = state[table].filter(r => q.filters.every(([k, v]) => r[k] === v));
    if (q.op === 'insert') {
      const inserted = [];
      for (const row of q.rows) {
        if (!state.noteColumn && 'note' in row) return { data: null, error: { message: 'column todos.note does not exist' } };
        const r = Object.assign({ id: newId('todo'), created_at: new Date(Date.now() + state.seq).toISOString() }, row);
        state[table].push(r); inserted.push(r);
      }
      return q.single ? { data: inserted[0], error: null } : { data: inserted, error: null };
    }
    if (q.op === 'update') {
      if (!state.noteColumn && 'note' in q.patch) return { data: null, error: { message: 'column todos.note does not exist' } };
      rows.forEach(r => Object.assign(r, q.patch));
      if (q.single) return rows.length ? { data: rows[0], error: null } : { data: null, error: { message: 'no rows returned' } };
      return { data: rows, error: null };
    }
    if (q.op === 'delete') { state[table] = state[table].filter(r => !rows.includes(r)); return { data: null, error: null }; }
    rows = rows.slice().sort((a, b) => a.created_at < b.created_at ? -1 : 1);
    return { data: rows, error: null };
  };
  const builder = {
    select() { return builder; },
    insert(rows) { q.op = 'insert'; q.rows = rows; return builder; },
    update(patch) { q.op = 'update'; q.patch = patch; return builder; },
    delete() { q.op = 'delete'; return builder; },
    eq(k, v) { q.filters.push([k, v]); return builder; },
    order() { return builder; },
    single() { q.single = true; return builder; },
    then(resolve, reject) { try { resolve(exec()); } catch (e) { reject(e); } },
  };
  return builder;
}
const fakeSupabase = { createClient: () => ({ auth: authApi(), from: query }) };
const origLoad = Module._load;
Module._load = function (request) {
  if (request === '@supabase/supabase-js') return fakeSupabase;
  return origLoad.apply(this, arguments);
};
process.env.SUPABASE_URL = 'http://fake.local';
process.env.SUPABASE_ANON_KEY = 'fake-anon';
process.env.SUPABASE_SERVICE_ROLE_KEY = 'fake-service';
const register = require(path.join(ROOT, 'api/auth/register.js'));
const login = require(path.join(ROOT, 'api/auth/login.js'));
const todos = require(path.join(ROOT, 'api/todos.js'));
const todoById = require(path.join(ROOT, 'api/todos/[id].js'));
let pass = 0, fail = 0;
function check(name, cond, detail) {
  if (cond) { pass++; console.log('PASS ' + name); }
  else { fail++; console.log('FAIL ' + name + (detail ? ' :: ' + detail : '')); }
}
async function call(handler, method, body, token, queryObj, url) {
  const req = { method, headers: token ? { authorization: 'Bearer ' + token } : {}, body: body || {}, query: queryObj || {}, url: url || '/' };
  const res = { statusCode: 0, payload: null,
    status(c) { this.statusCode = c; return this; },
    setHeader() { return this; },
    end(text) { try { this.payload = text ? JSON.parse(text) : null; } catch (e) { this.payload = text; } } };
  await handler(req, res);
  return res;
}
(async () => {
  let r = await call(register, 'POST', { email: 'a@test.dev', password: 'secret1' });
  check('注册成功 200', r.statusCode === 200, JSON.stringify(r.payload));
  check('注册无需确认时返回 access_token 可直接登录', !!(r.payload && r.payload.access_token), JSON.stringify(r.payload));
  check('注册响应形状含 user/needsConfirmation', !!(r.payload && r.payload.user && r.payload.needsConfirmation === false));
  r = await call(register, 'POST', { email: 'a@test.dev', password: 'secret1' });
  check('重复注册中文提示', r.statusCode === 400 && /已注册/.test(r.payload.error), JSON.stringify(r.payload));
  r = await call(register, 'POST', { email: 'b@test.dev', password: '123' });
  check('弱密码中文提示', r.statusCode === 400 && /至少/.test(r.payload.error));
  r = await call(register, 'POST', { email: 'not-an-email', password: 'secret1' });
  check('邮箱无@被拒', r.statusCode === 400);
  r = await call(register, 'POST', { email: '@', password: 'secret1' });
  check('邮箱仅@被拒', r.statusCode === 400, JSON.stringify(r.payload));
  r = await call(register, 'POST', { email: 'a@b', password: 'secret1' });
  check('邮箱无域名后缀被拒', r.statusCode === 400, JSON.stringify(r.payload));
  state.rateLimit.add('c@test.dev');
  r = await call(register, 'POST', { email: 'c@test.dev', password: 'secret1' });
  check('邮箱限流中文提示且不带原始错误', r.statusCode === 400 && /频率|稍后/.test(r.payload.error) && !/over_email/.test(r.payload.error), JSON.stringify(r.payload));
  state.confirmRequired = true;
  r = await call(register, 'POST', { email: 'd@test.dev', password: 'secret1' });
  check('需邮箱确认时 needsConfirmation=true 且无 token', r.statusCode === 200 && r.payload.needsConfirmation === true && !r.payload.access_token, JSON.stringify(r.payload));
  state.confirmRequired = false;
  r = await call(login, 'POST', { email: 'a@test.dev', password: 'secret1' });
  check('登录成功返回 token', r.statusCode === 200 && !!r.payload.access_token);
  const tokenA = r.payload.access_token;
  r = await call(login, 'POST', { email: 'a@test.dev', password: 'wrong-pass' });
  check('密码错误中文提示', r.statusCode === 400 && /不对/.test(r.payload.error));
  r = await call(login, 'POST', { email: 'd@test.dev', password: 'secret1' });
  check('邮箱未验证中文提示', r.statusCode === 400 && /未验证/.test(r.payload.error), JSON.stringify(r.payload));
  r = await call(login, 'POST', { email: 'c@test.dev', password: 'secret1' });
  check('登录限流中文提示', r.statusCode === 400 && /频繁|稍后/.test(r.payload.error), JSON.stringify(r.payload));
  await call(register, 'POST', { email: 'e@test.dev', password: 'secret2' });
  r = await call(login, 'POST', { email: 'e@test.dev', password: 'secret2' });
  const tokenB = r.payload.access_token;
  r = await call(todos, 'POST', { content: '买牛奶', priority: '高', tags: '生活,生活,购物', deadline: '2026-13-45', note: '低脂' }, tokenA);
  check('创建待办 200', r.statusCode === 200 && r.payload.todo.content === '买牛奶', JSON.stringify(r.payload));
  check('创建归一：标签去重/非法日期归 null', JSON.stringify(r.payload.todo.tags) === '["生活","购物"]' && r.payload.todo.deadline === null);
  check('note 列未迁移时创建不崩且备注不落库', r.statusCode === 200 && r.payload.todo.note === '');
  const todoId = r.payload.todo.id;
  r = await call(todos, 'POST', { content: '   ' }, tokenA);
  check('空内容 400', r.statusCode === 400);
  r = await call(todos, 'POST', { content: '写周报', tags: ['工作'] }, tokenA);
  const todo2 = r.payload.todo.id;
  r = await call(todos, 'GET', {}, tokenA);
  check('列表+stats 形状', r.statusCode === 200 && r.payload.todos.length === 2 && r.payload.stats.total === 2 && r.payload.stats.done === 0, JSON.stringify(r.payload));
  r = await call(todos, 'GET', {}, tokenA, { tag: '工作' }, '/api/todos?tag=x');
  check('标签筛选且 stats 按全部算', r.payload.todos.length === 1 && r.payload.stats.total === 2);
  r = await call(todoById, 'PATCH', { done: true }, tokenA, { id: todoId }, '/api/todos/' + todoId);
  check('PATCH 完成', r.statusCode === 200 && r.payload.todo.done === true);
  state.noteColumn = true;
  r = await call(todoById, 'PATCH', { note: '已加列备注' }, tokenA, { id: todoId }, '/api/todos/' + todoId);
  check('note 列迁移后备注落库', r.statusCode === 200 && r.payload.todo.note === '已加列备注', JSON.stringify(r.payload));
  state.noteColumn = false;
  r = await call(todoById, 'DELETE', {}, tokenA, { id: todo2 }, '/api/todos/' + todo2);
  check('DELETE 返回 ok', r.statusCode === 200 && r.payload.ok === true);
  r = await call(todos, 'GET', {}, tokenA);
  check('删除后列表剩 1 且 stats.done=1', r.payload.todos.length === 1 && r.payload.stats.done === 1);
  r = await call(todos, 'GET', {}, tokenB);
  check('他人列表为空', r.statusCode === 200 && r.payload.todos.length === 0 && r.payload.stats.total === 0);
  r = await call(todoById, 'PATCH', { content: '被篡改' }, tokenB, { id: todoId }, '/api/todos/' + todoId);
  check('越权 PATCH 不成功', r.statusCode !== 200, 'status=' + r.statusCode);
  await call(todoById, 'DELETE', {}, tokenB, { id: todoId }, '/api/todos/' + todoId);
  const afterDel = await call(todos, 'GET', {}, tokenA);
  check('越权 DELETE 后原数据仍在', afterDel.payload.todos.length === 1 && afterDel.payload.todos[0].content === '买牛奶');
  const userA = state.users.find(u => u.email === 'a@test.dev');
  r = await call(todos, 'POST', { content: '冒充写入', user_id: userA.id }, tokenB);
  const listA = await call(todos, 'GET', {}, tokenA);
  check('body 冒充 user_id 被忽略', r.statusCode === 200 && listA.payload.todos.every(t => t.content !== '冒充写入'));
  r = await call(todos, 'GET', {}, null);
  check('无 token 401', r.statusCode === 401);
  r = await call(todos, 'GET', {}, 'tok-nonexistent');
  check('伪造 token 401', r.statusCode === 401);
  const expired = issueSession(userA, -10);
  r = await call(todos, 'GET', {}, expired.access_token);
  check('过期 token 401 且中文提示', r.statusCode === 401 && /过期|重新登录/.test(r.payload.error), JSON.stringify(r.payload));
  r = await call(todos, 'GET', {}, tokenA);
  check('有效 token 仍可用', r.statusCode === 200);
  console.log('---');
  console.log('慢传感器契约汇总: PASS ' + pass + ' / FAIL ' + fail);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.log('FAIL 契约运行器异常 :: ' + (e && e.stack || e)); process.exit(1); });
"""

def main():
    node = shutil.which("node")
    if not node:
        print("FAIL 慢传感器：找不到 node，契约无法运行（CI 需 setup-node）")
        return 1
    print("慢传感器：本地假 Supabase 契约（五组），假库差异见文件头注释，不等于生产验证")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(RUNNER)
        runner = f.name
    try:
        proc = subprocess.run([node, runner, ROOT], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(runner)
    sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    return 1 if proc.returncode != 0 else 0

if __name__ == "__main__":
    sys.exit(main())
