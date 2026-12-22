const { createClient } = require('@supabase/supabase-js');
function env(name) { return process.env[name] || ''; }
function supabaseUrl() { return env('SUPABASE_URL') || env('NEXT_PUBLIC_SUPABASE_URL') || ''; }
function anonKey() { return env('SUPABASE_ANON_KEY') || env('NEXT_PUBLIC_SUPABASE_ANON_KEY') || ''; }
function serviceKey() { return env('SUPABASE_SERVICE_ROLE_KEY') || ''; }
function json(res, status, obj) { res.status(status).setHeader('Content-Type', 'application/json'); res.end(JSON.stringify(obj)); }
async function parseBody(req) {
  if (req.body && typeof req.body === 'object') return req.body;
  if (typeof req.body === 'string' && req.body) { try { return JSON.parse(req.body); } catch (e) { return {}; } }
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  const text = Buffer.concat(chunks).toString('utf8');
  if (!text) return {};
  try { return JSON.parse(text); } catch (e) { return {}; }
}
async function getUser(req) {
  const auth = req.headers.authorization || '';
  const token = auth.startsWith('Bearer ') ? auth.slice(7) : '';
  if (!token) return null;
  const url = supabaseUrl(); const key = anonKey();
  if (!url || !key) return null;
  const supabase = createClient(url, key);
  const { data, error } = await supabase.auth.getUser(token);
  if (error || !data.user) return null;
  return data.user;
}
function dbClient() {
  const url = supabaseUrl();
  const key = serviceKey() || anonKey();
  return createClient(url, key);
}
function parseTags(input) {
  const parts = Array.isArray(input) ? input : (typeof input === 'string' ? input.split(',') : []);
  const seen = {}; const out = [];
  parts.forEach(function (part) { let t = String(part).trim(); if (!t) return; if (t.length > 8) t = t.slice(0, 8); if (seen[t]) return; seen[t] = 1; out.push(t); });
  return out.slice(0, 5);
}
function normDeadline(v) {
  if (!v || typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return null;
  const d = new Date(v + 'T00:00:00Z');
  return (!isNaN(d) && d.toISOString().slice(0, 10) === v) ? v : null;
}
function normNote(v) {
  return typeof v === 'string' ? v.trim().slice(0, 200) : '';
}
function toApi(row) {
  return { id: row.id, content: row.content, done: !!row.done, priority: row.priority, deadline: row.deadline || null, tags: row.tags || [], repeat_rule: row.repeat_rule, note: normNote(row.note), created_at: row.created_at };
}
function queryTag(req) {
  let raw = req.query && req.query.tag;
  if (raw === undefined && req.url) {
    try { raw = new URL(req.url, 'http://localhost').searchParams.get('tag') || undefined; } catch (e) {}
  }
  if (Array.isArray(raw)) raw = raw[0];
  return typeof raw === 'string' ? raw.trim() : '';
}
module.exports = async (req, res) => {
  if (req.method === 'OPTIONS') { res.status(200).end(); return; }
  const url = supabaseUrl();
  if (!url || (!anonKey() && !serviceKey())) { json(res, 500, { error: '服务端未配置 Supabase，请联系管理员' }); return; }
  const user = await getUser(req);
  if (!user) { json(res, 401, { error: '登录已过期，请重新登录' }); return; }
  const db = dbClient();
  if (req.method === 'GET') {
    const { data, error } = await db.from('todos').select('*').eq('user_id', user.id).order('created_at', { ascending: true });
    if (error) { json(res, 500, { error: '云端读取失败，请重试' }); return; }
    const all = (data || []).map(toApi);
    const stats = { total: all.length, done: all.filter(function (t) { return t.done; }).length };
    const tag = queryTag(req);
    const todos = tag ? all.filter(function (t) { return (t.tags || []).indexOf(tag) >= 0; }) : all;
    json(res, 200, { todos: todos, stats: stats }); return;
  }
  if (req.method === 'POST') {
    const body = await parseBody(req);
    const content = String(body.content || '').trim();
    if (!content) { json(res, 400, { error: '请输入待办内容' }); return; }
    const priority = (body.priority === '高' || body.priority === '低') ? body.priority : '中';
    const deadline = normDeadline(body.deadline);
    const repeat_rule = (body.repeat_rule === '每天' || body.repeat_rule === '每周' || body.repeat_rule === '每月') ? body.repeat_rule : '不重复';
    // note 列需人工迁移后才存在（见 .harness/guides/note列迁移草稿.sql）：
    // 无备注时不写 note 列；有备注先带 note 写，失败则去掉 note 重试，保证加列前应用不崩。
    const note = normNote(body.note);
    const row = { user_id: user.id, content, done: false, priority, deadline, tags: parseTags(body.tags), repeat_rule };
    if (note) row.note = note;
    let { data, error } = await db.from('todos').insert([row]).select().single();
    if (error && note) { delete row.note; ({ data, error } = await db.from('todos').insert([row]).select().single()); }
    if (error) { json(res, 500, { error: '云端保存失败，请重试' }); return; }
    json(res, 200, { todo: toApi(data) }); return;
  }
  json(res, 405, { error: '方法不允许' });
};
