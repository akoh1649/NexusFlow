/**
 * ProjectPanel — 项目平台 v3 (完整重建)
 *
 * 新功能：
 *  • 每次任务完成自动写入 task_intro.json 并立即出现在列表里
 *  • 三个标签页：已完成任务 / 活跃项目 / 工具库
 *  • 任务卡片展示 summary / 输出文件 / 运行历史
 *  • 实时接收 WebSocket "task_auto_saved" 事件 → 无刷新推入顶部
 */
import { useState, useEffect, useCallback, useRef } from 'react';
import { theme } from '../theme';

const API = '';

// ── Icons ──────────────────────────────────────────────────────────────────────
const MODE_ICON = {
  agent:         '🤖',
  skill:         '⚡',
  swarm_offtime: '🕸',
  swarm_ontime:  '⚡🕸',
  chat:          '💬',
};

const EXT_ICON = {
  '.pdf':  '📄', '.xlsx': '📊', '.xls': '📊', '.csv': '📋',
  '.md':   '📝', '.txt':  '📄', '.docx':'📄', '.doc': '📄',
  '.png':  '🖼', '.jpg':  '🖼', '.jpeg':'🖼', '.gif': '🖼',
  '.py':   '🐍', '.js':   '📜', '.ts':  '📜', '.json':'🗂',
  '.zip':  '🗜', '.tar':  '🗜',
};

function fileIcon(ext) { return EXT_ICON[ext] || '📎'; }

function fmtSize(b) {
  if (!b) return '';
  if (b < 1024) return `${b} B`;
  if (b < 1048576) return `${(b / 1024).toFixed(1)} KB`;
  return `${(b / 1048576).toFixed(1)} MB`;
}

function fmtTime(ts) {
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  const now = new Date();
  const diff = (now - d) / 1000;
  if (diff < 60)    return '刚刚';
  if (diff < 3600)  return `${Math.round(diff / 60)} 分钟前`;
  if (diff < 86400) return `${Math.round(diff / 3600)} 小时前`;
  return d.toLocaleString('zh-CN', { month: 'short', day: 'numeric',
                                      hour: '2-digit', minute: '2-digit' });
}

function fmtDuration(s, e) {
  if (!s || !e) return '';
  const d = Math.round(e - s);
  return d < 60 ? `${d}s` : `${Math.floor(d / 60)}m ${d % 60}s`;
}

// ── Shared styles ─────────────────────────────────────────────────────────────
const btn = (accent = false, danger = false) => ({
  padding: '5px 12px', borderRadius: 7, fontSize: theme.fsSm, fontWeight: 700,
  cursor: 'pointer', border: `1px solid ${
    danger ? theme.dangerBorder : accent ? theme.accent + '55' : theme.border}`,
  background: danger ? theme.dangerBg : accent ? theme.accentAlpha : theme.bgElevated,
  color: danger ? theme.danger : accent ? theme.accent : theme.textSecondary,
  fontFamily: 'inherit', transition: theme.transitionFast,
});

const input = {
  width: '100%', padding: '8px 10px', borderRadius: 8,
  border: `1px solid ${theme.border}`, fontSize: theme.fsSm,
  fontFamily: 'inherit', color: theme.textPrimary,
  background: theme.bgSurface, outline: 'none', boxSizing: 'border-box', marginBottom: 8,
};

// ── RunHistory mini list ──────────────────────────────────────────────────────
function RunHistory({ projectId }) {
  const [runs, setRuns] = useState(null);

  useEffect(() => {
    fetch(`${API}/api/projects/${projectId}/runs`)
      .then(r => r.ok ? r.json() : { runs: [] })
      .then(d => setRuns(d.runs || []))
      .catch(() => setRuns([]));
  }, [projectId]);

  if (runs === null) return (
    <div style={{ color: theme.textMuted, fontSize: theme.fsSm, padding: '8px 0' }}>加载中…</div>
  );
  if (!runs.length) return (
    <div style={{ color: theme.textMuted, fontSize: theme.fsSm, padding: '8px 0' }}>暂无运行记录</div>
  );

  return (
    <div>
      {runs.slice(0, 5).map(run => {
        const ok = run.success;
        const interrupted = run.interrupted;
        const stColor = interrupted ? theme.yellow : ok ? theme.success : theme.danger;
        const stBg    = interrupted ? theme.warningBg : ok ? theme.successBg : theme.dangerBg;
        const stLabel = interrupted ? '⚡ 中断' : ok ? '✓ 成功' : '✗ 失败';

        return (
          <div key={run.run_id}
            style={{ display: 'flex', alignItems: 'center', gap: 8,
                     padding: '5px 0', borderBottom: `1px solid ${theme.borderLight}` }}>
            <span style={{ fontSize: theme.fsXs, fontWeight: 700, padding: '1px 6px',
                           borderRadius: 99, background: stBg, color: stColor,
                           border: `1px solid ${stColor}33`, flexShrink: 0 }}>
              {stLabel}
            </span>
            <span style={{ flex: 1, fontSize: theme.fsXs, color: theme.textSecondary }}>
              {fmtTime(run.started_at)}
              {fmtDuration(run.started_at, run.finished_at) && (
                <span style={{ color: theme.textMuted }}>
                  {' · '}{fmtDuration(run.started_at, run.finished_at)}
                </span>
              )}
            </span>
            {(run.files || []).length > 0 && (
              <span style={{ fontSize: theme.fsXs, color: theme.accent }}>
                {run.files.length} 个文件
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ── Task card (auto-saved) ────────────────────────────────────────────────────
function TaskCard({ task, onDelete, isNew }) {
  const [expanded, setExpanded] = useState(isNew);
  const [tab, setTab] = useState('files');
  const files = task.runs?.[0]?.files || [];

  return (
    <div style={{
      border: `1.5px solid ${isNew ? theme.accent + '88' : theme.border}`,
      borderRadius: 12, overflow: 'hidden', background: theme.bgSurface,
      marginBottom: 10,
      boxShadow: isNew ? `0 2px 12px ${theme.accent}22` : 'none',
      transition: 'box-shadow 0.4s ease',
    }}>
      {/* Card header */}
      <div
        onClick={() => setExpanded(e => !e)}
        style={{ display: 'flex', alignItems: 'flex-start', gap: 10,
                 padding: '11px 14px', cursor: 'pointer' }}
      >
        <span style={{ fontSize: theme.fsXl, lineHeight: 1, marginTop: 1, flexShrink: 0 }}>
          {MODE_ICON[task.mode] || '🤖'}
        </span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary,
                        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {task.title}
          </div>
          <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 2,
                        display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <span>{fmtTime(task.last_run_at || task.created_at)}</span>
            {files.length > 0 && (
              <span style={{ color: theme.accent }}>📎 {files.length} 个文件</span>
            )}
            <span style={{ background: theme.accentAlpha, color: theme.accent,
                           padding: '0 5px', borderRadius: 4, fontWeight: 600 }}>
              {task.mode || 'agent'}
            </span>
            {isNew && (
              <span style={{ background: theme.successBg, color: theme.success,
                             padding: '0 6px', borderRadius: 4, fontWeight: 700,
                             fontSize: theme.fsXs, letterSpacing: '0.5px' }}>
                ✦ 新保存
              </span>
            )}
          </div>
        </div>
        <span style={{ color: theme.textMuted, fontSize: theme.fsSm, flexShrink: 0, marginTop: 2 }}>
          {expanded ? '▲' : '▼'}
        </span>
      </div>

      {/* Expanded content */}
      {expanded && (
        <div style={{ borderTop: `1px solid ${theme.borderLight}`, background: theme.bg }}>
          {/* Sub-tabs */}
          <div style={{ display: 'flex', borderBottom: `1px solid ${theme.borderLight}`,
                        background: theme.bgSurface }}>
            {[
              ['files',   `📎 文件 (${files.length})`],
              ['summary', '📝 摘要'],
              ['history', '🕒 历史'],
              ['setup',   '⚙️ 自动化'],
            ].map(([id, label]) => (
              <button key={id} onClick={() => setTab(id)} style={{
                flex: 1, padding: '7px 0', border: 'none', fontFamily: 'inherit',
                background: tab === id ? theme.bgElevated : 'transparent',
                borderBottom: tab === id ? `2px solid ${theme.accent}` : '2px solid transparent',
                color: tab === id ? theme.accent : theme.textSecondary,
                fontWeight: tab === id ? 700 : 400, fontSize: theme.fsSm, cursor: 'pointer',
              }}>{label}</button>
            ))}
          </div>

          <div style={{ padding: '10px 14px' }}>
            {/* Files tab */}
            {tab === 'files' && (
              files.length === 0 ? (
                <div style={{ textAlign: 'center', color: theme.textMuted,
                              fontSize: theme.fsSm, padding: '12px 0' }}>
                  <div style={{ fontSize: 22, marginBottom: 4 }}>📭</div>
                  此次运行无输出文件
                </div>
              ) : (
                <div>
                  {files.map((f, i) => (
                    <a key={i}
                      href={`${API}/api/projects/${task.id}/runs/${task.runs[0].run_id}/files/${f.path}`}
                      target="_blank" rel="noreferrer"
                      style={{
                        display: 'flex', alignItems: 'center', gap: 8,
                        padding: '7px 6px', textDecoration: 'none',
                        borderRadius: 7, marginBottom: 3,
                        background: theme.bgSurface, border: `1px solid ${theme.borderLight}`,
                      }}
                    >
                      <span style={{ fontSize: theme.fsLg }}>{fileIcon(f.ext)}</span>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontSize: theme.fsSm, color: theme.accent, fontWeight: 600,
                                      overflow: 'hidden', textOverflow: 'ellipsis',
                                      whiteSpace: 'nowrap' }}>
                          {f.name}
                        </div>
                        {f.size > 0 && (
                          <div style={{ fontSize: theme.fsXs, color: theme.textMuted }}>
                            {fmtSize(f.size)}
                          </div>
                        )}
                      </div>
                      <span style={{ fontSize: theme.fsSm, color: theme.textMuted }}>↗</span>
                    </a>
                  ))}
                </div>
              )
            )}

            {/* Setup/Automation tab */}
            {tab === 'setup' && (
              <div style={{ padding: '4px 0' }}>
                <div style={{ fontSize: theme.fsMd, fontWeight:700, color: theme.textPrimary, marginBottom: 8 }}>🎯 任务自动化设置</div>
                <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 12, lineHeight: 1.6 }}>
                  在此设置任务的测试运行和自动调度。设置完成后，系统将按照计划自动执行此任务。
                </div>
                <TaskSetupMini taskId={task.id} />
              </div>
            )}

          {/* Summary tab */}
            {tab === 'summary' && (
              <div>
                {task.goal && (
                  <div style={{ marginBottom: 8 }}>
                    <div style={{ fontSize: theme.fsXs, color: theme.textMuted, fontWeight: 700,
                                  textTransform: 'uppercase', marginBottom: 3 }}>🎯 任务目标</div>
                    <div style={{ fontSize: theme.fsSm, color: theme.textSecondary,
                                  background: theme.bgSurface, borderRadius: 7, padding: '7px 9px',
                                  border: `1px solid ${theme.borderLight}`,
                                  lineHeight: 1.6 }}>
                      {task.goal}
                    </div>
                  </div>
                )}
                {task.plan_summary && (
                  <div>
                    <div style={{ fontSize: theme.fsXs, color: theme.textMuted, fontWeight: 700,
                                  textTransform: 'uppercase', marginBottom: 3 }}>📋 执行摘要</div>
                    <div style={{ fontSize: theme.fsSm, color: theme.textSecondary,
                                  background: theme.bgSurface, borderRadius: 7, padding: '7px 9px',
                                  border: `1px solid ${theme.borderLight}`,
                                  lineHeight: 1.7, whiteSpace: 'pre-wrap' }}>
                      {task.plan_summary}
                    </div>
                  </div>
                )}
                {!task.goal && !task.plan_summary && (
                  <div style={{ color: theme.textMuted, fontSize: theme.fsSm, textAlign: 'center',
                                padding: '12px 0' }}>暂无摘要</div>
                )}
              </div>
            )}

            {/* History tab */}
            {tab === 'history' && <RunHistory projectId={task.id} />}
          </div>

          {/* Card footer */}
          <div style={{ borderTop: `1px solid ${theme.borderLight}`, padding: '7px 14px',
                        display: 'flex', justifyContent: 'flex-end', background: theme.bgSurface }}>
            <button onClick={() => onDelete(task.id)} style={btn(false, true)}>
              🗑 删除
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Active project card ────────────────────────────────────────────────────────
const STATUS_STYLE = {
  draft:     { bg: theme.bgElevated, color: theme.textMuted, border: theme.borderStrong, icon: '📝' },
  active:    { bg: theme.successBg, color: theme.success, border: theme.successBorder, icon: '✅' },
  paused:    { bg: theme.warningBg, color: theme.warning, border: theme.warningBorder, icon: '⏸' },
  error:     { bg: theme.dangerBg, color: theme.danger, border: theme.dangerBorder, icon: '❌' },
  running:   { bg: theme.accentDim, color: theme.accent, border: theme.accentBorder, icon: '🔄' },
  completed: { bg: theme.accentAlpha, color: theme.accent, border: theme.accent + '44', icon: '✓' },
};

// ── TaskSetupMini — inline version of PostCompletionDialog for TaskCard ─────
function TaskSetupMini({ taskId }) {
  const [schedule, setSchedule] = useState('manual');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [testRunning, setTestRunning] = useState(false);
  const [testResult, setTestResult] = useState(null);

  const OPTS = [
    { value:'manual', label:'手动' },
    { value:'every_1h', label:'每 1 小时' },
    { value:'every_6h', label:'每 6 小时' },
    { value:'every_day', label:'每天' },
    { value:'every_week', label:'每周' },
  ];

  const save = async () => {
    setSaving(true);
    try {
      await fetch(`/api/projects/${taskId}/schedule`, { method:'PATCH', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ schedule }) });
      setSaved(true); setTimeout(() => setSaved(false), 2000);
    } catch {} finally { setSaving(false); }
  };
  const test = async () => {
    setTestRunning(true); setTestResult(null);
    try {
      const r = await fetch(`/api/projects/${taskId}/run`, { method:'POST' });
      const d = await r.json();
      setTestResult({ ok: r.ok, msg: r.ok ? '✓ 测试运行已启动' : (d.detail || '启动失败') });
    } catch (e) { setTestResult({ ok:false, msg: e.message }); }
    setTestRunning(false);
  };
  return (
    <div style={{ display:'flex', flexDirection:'column', gap:10 }}>
      <div style={{ display:'flex', gap:8, alignItems:'center', flexWrap:'wrap' }}>
        <select value={schedule} onChange={e => setSchedule(e.target.value)} style={{ padding:'6px 10px', borderRadius:7, border:`1px solid ${theme.border}`, background: theme.bgInput, color: theme.textPrimary, fontSize: theme.fsSm, fontFamily:'inherit', outline:'none' }}>
          {OPTS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
        <button onClick={save} disabled={saving} style={{ padding:'6px 14px', borderRadius:7, border:'none', background:`linear-gradient(135deg,${theme.accent},#6878d8)`, color:'#fff', cursor:'pointer', fontSize: theme.fsSm, fontWeight:600, fontFamily:'inherit' }}>
          {saving ? '保存中…' : '⏰ 设置调度'}
        </button>
        {saved && <span style={{ color: theme.success, fontSize: theme.fsSm }}>✓ 已保存</span>}
      </div>
      <div style={{ display:'flex', gap:8, alignItems:'center' }}>
        <button onClick={test} disabled={testRunning} style={{ padding:'6px 14px', borderRadius:7, border:`1px solid ${theme.accentBorder}`, background: theme.accentAlpha, color: theme.textAccent, cursor:'pointer', fontSize: theme.fsSm, fontWeight:600, fontFamily:'inherit' }}>
          {testRunning ? '运行中…' : '▶ 测试运行'}
        </button>
        {testResult && <span style={{ fontSize: theme.fsSm, color: testResult.ok ? theme.success : theme.danger }}>{testResult.msg}</span>}
      </div>
    </div>
  );
}

// ── PostCompletionDialog — test + auto-run setup after task finishes ──────────
function PostCompletionDialog({ task, onClose, onScheduled }) {
  const [tab,          setTab]          = useState('test');   // 'test' | 'schedule'
  const [testRunning,  setTestRunning]  = useState(false);
  const [testResult,   setTestResult]   = useState(null);
  const [schedule,     setSchedule]     = useState('manual');
  const [customCron,   setCustomCron]   = useState('');
  const [saving,       setSaving]       = useState(false);
  const [saved,        setSaved]        = useState(false);

  const SCHEDULE_OPTIONS = [
    { value: 'manual',    label: '手动运行',     desc: '不自动执行，需手动触发' },
    { value: 'every_1h',  label: '每 1 小时',    desc: '每 60 分钟自动执行一次' },
    { value: 'every_6h',  label: '每 6 小时',    desc: '每天 4 次，适合定期汇总' },
    { value: 'every_day', label: '每天',          desc: '每 24 小时自动执行，适合日报' },
    { value: 'every_week',label: '每周',          desc: '每 7 天自动执行，适合周报' },
    { value: 'custom',    label: '自定义 Cron',   desc: '输入 cron 表达式（5 位）' },
  ];

  const runTest = async () => {
    if (!task?.id) return;
    setTestRunning(true); setTestResult(null);
    try {
      const r = await fetch(`/api/projects/${task.id}/run`, { method: 'POST' });
      const d = await r.json();
      setTestResult({ ok: r.ok && (d.ok || d.run_id), msg: r.ok ? `✓ 测试运行已启动 (run_id: ${d.run_id || '—'})` : (d.detail || d.error || '启动失败') });
    } catch (e) { setTestResult({ ok: false, msg: e.message }); }
    setTestRunning(false);
  };

  const saveSchedule = async () => {
    if (!task?.id) return;
    setSaving(true);
    const finalSchedule = schedule === 'custom' ? customCron.trim() : schedule;
    try {
      await fetch(`/api/projects/${task.id}/schedule`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ schedule: finalSchedule }),
      });
      setSaved(true); setTimeout(() => setSaved(false), 2500);
      if (onScheduled) onScheduled(finalSchedule);
    } catch (e) { alert('保存失败: ' + e.message); }
    setSaving(false);
  };

  const inputStyle = { width: '100%', padding: '8px 10px', borderRadius: 7, border: `1px solid ${theme.border}`, background: theme.bgInput, color: theme.textPrimary, fontSize: theme.fsMd, outline: 'none', boxSizing: 'border-box', fontFamily: 'inherit' };

  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 500, background: theme.bgOverlay, display: 'flex', alignItems: 'center', justifyContent: 'center' }}
      onClick={e => e.target === e.currentTarget && onClose()}>
      <div style={{ width: 520, background: theme.bgSurface, borderRadius: 16, border: `1px solid ${theme.border}`, boxShadow: theme.shadowXl, overflow: 'hidden' }}>

        {/* Header */}
        <div style={{ padding: '14px 18px 12px', borderBottom: `1px solid ${theme.border}`, display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{ fontSize: 22 }}>🎯</span>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary }}>任务完成后操作</div>
            <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 2 }}>{task?.title || '任务'}</div>
          </div>
          <button onClick={onClose} style={{ width:28, height:28, borderRadius:'50%', border:'none', background: theme.bgHover, color: theme.textMuted, cursor:'pointer', fontSize: theme.fsLg, display:'flex', alignItems:'center', justifyContent:'center' }}>✕</button>
        </div>

        {/* Tab bar */}
        <div style={{ display: 'flex', borderBottom: `1px solid ${theme.border}` }}>
          {[['test','🧪 测试运行'],['schedule','⏰ 自动运行']].map(([id, label]) => (
            <button key={id} onClick={() => setTab(id)} style={{ flex:1, padding:'9px 0', border:'none', cursor:'pointer', background: tab===id ? theme.bgSurface : 'transparent', borderBottom:`2px solid ${tab===id ? theme.accent : 'transparent'}`, fontSize: theme.fsMd, fontWeight: tab===id ? 600 : 400, color: tab===id ? theme.textAccent : theme.textMuted, fontFamily:'inherit', transition: theme.transition }}>
              {label}
            </button>
          ))}
        </div>

        <div style={{ padding: '16px 18px 20px' }}>
          {tab === 'test' && (
            <div>
              <p style={{ fontSize: theme.fsMd, color: theme.textSecondary, marginBottom: 14, lineHeight: 1.6 }}>
                使用相同配置立即执行一次测试运行，验证任务逻辑是否正确。
                测试结果将保存至 Projects 面板中。
              </p>
              <button onClick={runTest} disabled={testRunning} style={{ padding:'9px 22px', borderRadius:9, border:'none', cursor: testRunning ? 'default' : 'pointer', background: testRunning ? theme.border : `linear-gradient(135deg, ${theme.accent}, #6878d8)`, color:'#fff', fontSize: theme.fsMd, fontWeight:700, fontFamily:'inherit', boxShadow: testRunning ? 'none' : `0 3px 12px ${theme.accentBorder}` }}>
                {testRunning ? '⏳ 测试运行中…' : '▶ 立即测试运行'}
              </button>
              {testResult && (
                <div style={{ marginTop: 12, padding: '10px 14px', borderRadius: 8, background: testResult.ok ? theme.successBg : theme.dangerBg, border: `1px solid ${testResult.ok ? theme.successBorder : theme.dangerBorder}`, fontSize: theme.fsMd, color: testResult.ok ? theme.success : theme.danger }}>
                  {testResult.msg}
                </div>
              )}
            </div>
          )}

          {tab === 'schedule' && (
            <div>
              <p style={{ fontSize: theme.fsMd, color: theme.textSecondary, marginBottom: 14, lineHeight: 1.6 }}>
                设置自动运行计划，系统将按指定周期自动重复执行此任务。
              </p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 14 }}>
                {SCHEDULE_OPTIONS.map(opt => (
                  <label key={opt.value} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '10px 12px', borderRadius: 9, border: `1.5px solid ${schedule === opt.value ? theme.accentBorder : theme.borderLight}`, background: schedule === opt.value ? theme.accentAlpha : theme.bgSurface, cursor: 'pointer', transition: theme.transition }}>
                    <input type="radio" name="schedule" value={opt.value} checked={schedule === opt.value} onChange={() => setSchedule(opt.value)} style={{ marginTop: 3 }} />
                    <div>
                      <div style={{ fontSize: theme.fsMd, fontWeight: 600, color: theme.textPrimary }}>{opt.label}</div>
                      <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 2 }}>{opt.desc}</div>
                    </div>
                  </label>
                ))}
              </div>
              {schedule === 'custom' && (
                <div style={{ marginBottom: 14 }}>
                  <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, marginBottom: 4, fontWeight: 500 }}>Cron 表达式（分 时 日 月 周）</div>
                  <input value={customCron} onChange={e => setCustomCron(e.target.value)} placeholder="0 9 * * 1  （每周一上午 9:00）" style={inputStyle} />
                  <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 3 }}>
                    示例：<code>0 8 * * *</code> 每天 8:00 &nbsp;·&nbsp; <code>0 */6 * * *</code> 每 6 小时 &nbsp;·&nbsp; <code>0 9 * * 1</code> 每周一
                  </div>
                </div>
              )}
              <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                <button onClick={saveSchedule} disabled={saving} style={{ padding:'8px 22px', borderRadius:8, border:'none', cursor: saving ? 'default' : 'pointer', background: saving ? theme.border : `linear-gradient(135deg, ${theme.accent}, #6878d8)`, color:'#fff', fontSize: theme.fsMd, fontWeight:700, fontFamily:'inherit' }}>
                  {saving ? '保存中…' : '⏰ 保存调度计划'}
                </button>
                {saved && <span style={{ fontSize: theme.fsSm, color: theme.success, fontWeight: 600 }}>✓ 已保存</span>}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function ActiveProjectCard({ project, onRun, onPublish, onPause, onDelete, onRefresh }) {
  const [expanded, setExpanded] = useState(false);
  const st = STATUS_STYLE[project.status] || STATUS_STYLE.draft;

  return (
    <div style={{ border: `1.5px solid ${expanded ? theme.accent + '55' : theme.border}`,
                  borderRadius: 12, overflow: 'hidden', background: theme.bgSurface, marginBottom: 10 }}>
      <div onClick={() => setExpanded(e => !e)}
        style={{ display: 'flex', alignItems: 'center', gap: 10,
                 padding: '11px 14px', cursor: 'pointer' }}>
        <span style={{ fontSize: theme.fsLg }}>{st.icon}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary,
                        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {project.title}
          </div>
          <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 1 }}>
            运行 {project.run_count || 0} 次
            {project.success_count ? ` · ${project.success_count} 次成功` : ''}
          </div>
        </div>
        <span style={{
          fontSize: theme.fsXs, fontWeight: 700, padding: '2px 8px', borderRadius: 99,
          background: st.bg, border: `1px solid ${st.border}`, color: st.color,
          flexShrink: 0,
        }}>{project.status}</span>
        {project.status === 'draft' && (
          <button onClick={e => { e.stopPropagation(); onPublish(project.id); }}
            style={btn(true)}>📦 发布</button>
        )}
        {project.status === 'active' && <>
          <button onClick={e => { e.stopPropagation(); onRun(project.id); }}
            style={{ ...btn(true), color: theme.success }}>▶ 运行</button>
          <button onClick={e => { e.stopPropagation(); onPause(project.id); }}
            style={btn()}>⏸</button>
        </>}
        <span style={{ color: theme.textMuted, fontSize: theme.fsSm }}>{expanded ? '▲' : '▼'}</span>
      </div>

      {expanded && (
        <div style={{ borderTop: `1px solid ${theme.borderLight}`, background: theme.bg,
                      padding: '12px 14px' }}>
          {project.goal && (
            <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, marginBottom: 8,
                          background: theme.bgSurface, borderRadius: 7, padding: '7px 9px',
                          border: `1px solid ${theme.borderLight}` }}>
              🎯 {project.goal}
            </div>
          )}
          {project.schedule && (
            <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 8 }}>
              🕐 调度：{project.schedule}
            </div>
          )}
          <RunHistory projectId={project.id} />
          <div style={{ marginTop: 8, textAlign: 'right' }}>
            <button onClick={() => onDelete(project.id)} style={btn(false, true)}>
              🗑 删除
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Create project form ───────────────────────────────────────────────────────
function CreateProjectForm({ onCreated, onCancel }) {
  const [title, setTitle]     = useState('');
  const [goal, setGoal]       = useState('');
  const [schedule, setSchedule] = useState('');

  const handleCreate = async () => {
    if (!title.trim()) return;
    await fetch(`${API}/api/projects`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title, goal, schedule }),
    });
    onCreated();
  };

  return (
    <div style={{ border: `1.5px solid ${theme.accent}55`, borderRadius: 12,
                  padding: 14, marginBottom: 16, background: theme.accentAlpha }}>
      <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary,
                    marginBottom: 10 }}>➕ 新建活跃项目</div>
      <input placeholder="项目名称" value={title} onChange={e => setTitle(e.target.value)}
        style={input} autoFocus />
      <textarea placeholder="项目目标（例：每天分析 AI 新闻生成简报）"
        value={goal} onChange={e => setGoal(e.target.value)}
        rows={3} style={{ ...input, resize: 'vertical' }} />
      <select value={schedule} onChange={e => setSchedule(e.target.value)}
        style={{ ...input, marginBottom: 10, cursor: 'pointer' }}>
        <option value="">手动运行</option>
        <option value="every_hour">每小时</option>
        <option value="every_6h">每 6 小时</option>
        <option value="every_day">每天</option>
        <option value="every_week">每周</option>
      </select>
      <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
        <button onClick={onCancel} style={btn()}>取消</button>
        <button onClick={handleCreate} style={btn(true)}>创建</button>
      </div>
    </div>
  );
}

// ── ToolsTab ──────────────────────────────────────────────────────────────────
function ToolsTab() {
  const [tools, setTools] = useState(null);
  const [stats, setStats] = useState(null);

  useEffect(() => {
    fetch(`${API}/api/toolset`)
      .then(r => r.ok ? r.json() : { tools: [], summary: null })
      .then(d => { setTools(d.tools || []); setStats(d.summary || null); })
      .catch(() => { setTools([]); });
  }, []);

  if (tools === null) return (
    <div style={{ textAlign: 'center', color: theme.textMuted, padding: 30 }}>加载中…</div>
  );

  return (
    <>
      {stats && (
        <div style={{ background: theme.bgElevated,
                      border: `1px solid ${theme.accentBorder}`, borderRadius: 12,
                      padding: '12px 14px', marginBottom: 14,
                      display: 'flex', gap: 20 }}>
          {[['总工具数', stats.total_tools],
            ['总使用次数', stats.total_uses],
            ['分类数', Object.keys(stats.by_category || {}).length],
          ].map(([label, value]) => (
            <div key={label}>
              <div style={{ fontSize: theme.fsXs, color: theme.accent, fontWeight: 600,
                            textTransform: 'uppercase' }}>{label}</div>
              <div style={{ fontSize: 20, fontWeight: 800, color: theme.accent }}>{value}</div>
            </div>
          ))}
        </div>
      )}
      {!tools.length ? (
        <div style={{ textAlign: 'center', color: theme.textMuted,
                      padding: '40px 20px', background: theme.bg, borderRadius: 12 }}>
          <div style={{ fontSize: 32, marginBottom: 10 }}>🔧</div>
          <div style={{ fontWeight: 700, marginBottom: 6 }}>工具库为空</div>
          <div style={{ fontSize: theme.fsSm }}>Agent 生成的可复用工具会自动注册到这里</div>
        </div>
      ) : tools.map(tool => (
        <div key={tool.id}
          style={{ border: `1px solid ${theme.border}`, borderRadius: 10,
                   padding: '10px 12px', marginBottom: 8, background: theme.bgSurface }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
            <span style={{ fontSize: theme.fsSm, padding: '1px 7px', borderRadius: 99,
                           background: theme.accentAlpha, color: theme.accent,
                           fontWeight: 700 }}>{tool.category}</span>
            <span style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary }}>
              {tool.name}
            </span>
            <span style={{ marginLeft: 'auto', fontSize: theme.fsXs, color: theme.textMuted }}>
              ×{tool.use_count} · ⭐{(tool.quality * 100).toFixed(0)}%
            </span>
          </div>
          <div style={{ fontSize: theme.fsSm, color: theme.textSecondary }}>{tool.description}</div>
        </div>
      ))}
    </>
  );
}

// ═══════════════════════════════════════════════════════════════════════════════
//  Main ProjectPanel
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Props:
 *   open           — whether panel is visible
 *   onClose        — close callback
 *   newTaskEvent   — latest task_auto_saved WS event (passed from App.jsx)
 */
export function ProjectPanel({ open, onClose, newTaskEvent }) {
  const [tab, setTab]               = useState('tasks');
  const [tasks, setTasks]           = useState([]);
  const [projects, setProjects]     = useState([]);
  const [loading, setLoading]       = useState(false);
  const [newIds, setNewIds]         = useState(new Set());  // highlight freshly added
  const [creating, setCreating]     = useState(false);
  const prevEventRef                = useRef(null);

  // ── Load data ───────────────────────────────────────────────────────────────
  const loadTasks = useCallback(async () => {
    setLoading(true);
    try {
      const r = await fetch(`${API}/api/tasks`);
      if (r.ok) setTasks((await r.json()).tasks || []);
    } catch {} finally { setLoading(false); }
  }, []);

  const loadProjects = useCallback(async () => {
    try {
      const r = await fetch(`${API}/api/projects`);
      if (r.ok) {
        const all = (await r.json()).projects || [];
        setProjects(all.filter(p => p.status !== 'completed'));
      }
    } catch {}
  }, []);

  useEffect(() => {
    if (open) { loadTasks(); loadProjects(); }
  }, [open, loadTasks, loadProjects]);

  // ── React to live task_auto_saved WS event ──────────────────────────────────
  useEffect(() => {
    if (!newTaskEvent || newTaskEvent === prevEventRef.current) return;
    prevEventRef.current = newTaskEvent;

    // Auto-switch to tasks tab and show the new entry at top
    setTab('tasks');
    const pid = newTaskEvent.project_id;

    setTasks(prev => {
      const exists = prev.findIndex(t => t.id === pid);
      const newEntry = {
        id:           pid,
        title:        newTaskEvent.title,
        goal:         newTaskEvent.goal,
        plan_summary: newTaskEvent.summary,
        mode:         newTaskEvent.mode,
        status:       'completed',
        last_run_at:  newTaskEvent.saved_at,
        created_at:   newTaskEvent.saved_at,
        run_count:    1,
        success_count: 1,
        runs: [{
          run_id:      newTaskEvent.run_id,
          started_at:  newTaskEvent.saved_at,
          finished_at: newTaskEvent.saved_at,
          success:     true,
          files:       newTaskEvent.files || [],
        }],
      };
      if (exists >= 0) {
        const updated = [...prev];
        updated[exists] = newEntry;
        return updated;
      }
      return [newEntry, ...prev];
    });

    setNewIds(s => new Set([...s, pid]));
    // Remove "new" badge after 8s
    setTimeout(() => setNewIds(s => { const ns = new Set(s); ns.delete(pid); return ns; }), 8000);
  }, [newTaskEvent]);

  if (!open) return null;

  // ── Actions ─────────────────────────────────────────────────────────────────
  const deleteTask = async (id) => {
    if (!window.confirm('确认删除此任务记录？')) return;
    await fetch(`${API}/api/tasks/${id}`, { method: 'DELETE' });
    setTasks(prev => prev.filter(t => t.id !== id));
  };

  const deleteProject = async (id) => {
    if (!window.confirm('确认删除？')) return;
    await fetch(`${API}/api/projects/${id}`, { method: 'DELETE' });
    loadProjects();
  };

  const runProject = async (id) => {
    await fetch(`${API}/api/projects/${id}/run`, { method: 'POST' });
    setTimeout(loadProjects, 1000);
  };

  const publishProject = async (id) => {
    await fetch(`${API}/api/projects/${id}/publish`, { method: 'POST' });
    loadProjects();
  };

  const pauseProject = async (id) => {
    await fetch(`${API}/api/projects/${id}/pause`, { method: 'POST' });
    loadProjects();
  };

  const TABS = [
    ['tasks',    `✅ 已完成任务 (${tasks.length})`],
    ['projects', `📁 活跃项目 (${projects.length})`],
    ['tools',    '🔧 工具库'],
  ];

  return (
    <>
      {/* Backdrop */}
      <div onClick={onClose}
        style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.28)',
                 zIndex: 999, backdropFilter: 'blur(3px)' }} />

      {/* Panel */}
      <div style={{
        position: 'fixed', right: 0, top: 0, bottom: 0, width: 560,
        background: theme.bgSurface, zIndex: 1000,
        boxShadow: '-6px 0 40px rgba(0,0,0,0.14)',
        display: 'flex', flexDirection: 'column',
        fontFamily: theme.fontSans,
      }}>
        {/* Header */}
        <div style={{
          padding: '15px 20px', borderBottom: `1px solid ${theme.border}`,
          display: 'flex', alignItems: 'center', gap: 10,
          background: `linear-gradient(135deg, ${theme.bgSurface}, #fff)`,
        }}>
          <span style={{ fontSize: 22 }}>📂</span>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary }}>
              项目平台
            </div>
            <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 1 }}>
              每次任务完成自动记录 · 输出文件永久保存 · 支持定时调度
            </div>
          </div>
          <button onClick={onClose}
            style={{ border: 'none', background: 'none', cursor: 'pointer',
                     color: theme.textMuted, fontSize: 20, lineHeight: 1 }}>
            ×
          </button>
        </div>

        {/* Tabs */}
        <div style={{ display: 'flex', borderBottom: `1px solid ${theme.border}`,
                      background: theme.bg }}>
          {TABS.map(([id, label]) => (
            <button key={id} onClick={() => setTab(id)} style={{
              flex: 1, padding: '10px 4px', border: 'none', fontFamily: 'inherit',
              background: tab === id ? theme.bgSurface : 'transparent',
              borderBottom: tab === id ? `2.5px solid ${theme.accent}` : '2.5px solid transparent',
              color: tab === id ? theme.accent : theme.textSecondary,
              fontWeight: tab === id ? 700 : 500, fontSize: theme.fsSm, cursor: 'pointer',
            }}>{label}</button>
          ))}
        </div>

        {/* Content */}
        <div style={{ flex: 1, overflowY: 'auto', padding: 20 }}>

          {/* ── Tasks tab ─── */}
          {tab === 'tasks' && (
            loading ? (
              <div style={{ textAlign: 'center', color: theme.textMuted, padding: 40 }}>
                加载中…
              </div>
            ) : !tasks.length ? (
              <div style={{ textAlign: 'center', color: theme.textMuted,
                            padding: '50px 20px', background: theme.bg,
                            borderRadius: 14 }}>
                <div style={{ fontSize: 40, marginBottom: 12 }}>📋</div>
                <div style={{ fontWeight: 700, fontSize: theme.fsMd, marginBottom: 6 }}>
                  暂无已完成任务
                </div>
                <div style={{ fontSize: theme.fsSm, lineHeight: 1.7 }}>
                  运行任何 Agent / Skill / Swarm 任务后<br />
                  系统会自动保存结果到这里<br />
                  <span style={{ color: theme.accent, fontWeight: 600 }}>无需手动操作</span>
                </div>
              </div>
            ) : (
              tasks.map(task => (
                <TaskCard
                  key={task.id}
                  task={task}
                  onDelete={deleteTask}
                  isNew={newIds.has(task.id)}
                />
              ))
            )
          )}

          {/* ── Projects tab ─── */}
          {tab === 'projects' && (
            <>
              {creating ? (
                <CreateProjectForm
                  onCreated={() => { setCreating(false); loadProjects(); }}
                  onCancel={() => setCreating(false)}
                />
              ) : (
                <button onClick={() => setCreating(true)} style={{
                  width: '100%', padding: '10px 0', marginBottom: 16,
                  border: `1.5px dashed ${theme.border}`, borderRadius: 10,
                  background: 'transparent', color: theme.textMuted, fontSize: theme.fsSm,
                  fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit',
                }}>
                  ➕ 新建定时项目
                </button>
              )}

              {!projects.length ? (
                <div style={{ textAlign: 'center', color: theme.textMuted,
                              padding: '40px 20px', background: theme.bg,
                              borderRadius: 12 }}>
                  <div style={{ fontSize: 32, marginBottom: 10 }}>⚙️</div>
                  <div style={{ fontWeight: 700, marginBottom: 6 }}>暂无活跃项目</div>
                  <div style={{ fontSize: theme.fsSm }}>创建项目设置定时自动运行</div>
                </div>
              ) : projects.map(p => (
                <ActiveProjectCard
                  key={p.id} project={p}
                  onRun={runProject}
                  onPublish={publishProject}
                  onPause={pauseProject}
                  onDelete={deleteProject}
                  onRefresh={loadProjects}
                />
              ))}
            </>
          )}

          {/* ── Tools tab ─── */}
          {tab === 'tools' && <ToolsTab />}
        </div>

        {/* Footer status */}
        <div style={{
          borderTop: `1px solid ${theme.border}`, padding: '8px 20px',
          fontSize: theme.fsXs, color: theme.textMuted, background: theme.bgSurface,
          display: 'flex', gap: 16,
        }}>
          <span>✅ {tasks.length} 已完成任务</span>
          <span>📁 {projects.length} 活跃项目</span>
          <span style={{ marginLeft: 'auto', color: theme.accent }}>
            任务完成后自动保存 ✦
          </span>
        </div>
      </div>
    </>
  );
}
