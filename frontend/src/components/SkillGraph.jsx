/**
 * SkillGraph — Real-time Skill execution visualizer.
 *
 * Mirrors SwarmGraph's architecture: DAG task canvas + stats header.
 * Skill-mode specific additions:
 *   • Amber/terracotta color scheme (vs swarm's blue)
 *   • Skill pills row: loaded skills with live status badges
 *   • Task DAG driven by task_started / task_completed / task_failed events
 *     (agent-mode sequential, not swarm parallel — deps still used for layout)
 *   • Execution path breadcrumb adapted for skill phases
 */
import { useMemo, useEffect, useRef, useState, useCallback } from 'react';
import { theme } from '../theme';

// ── Layout constants (same as SwarmGraph) ─────────────────────────────────────
const NODE_W  = 200;
const NODE_H  = 90;
const H_GAP   = 80;
const V_GAP   = 14;
const PAD_Y   = 20;
const PAD_X   = 20;
const MIN_CANVAS_H    = 180;
const ROWS_PER_VIEWPORT = 4;

// ── Skill-themed palette ───────────────────────────────────────────────────────
const SK = {
  amber:      '#b05d0f',
  amberBg:    'rgba(176,93,15,0.09)',
  amberBorder:'rgba(176,93,15,0.28)',
  terra:      '#9a3412',
  terraBg:    'rgba(154,52,18,0.08)',
  terraBorder:'rgba(154,52,18,0.26)',
  violet:     '#6d28d9',
  violetBg:   'rgba(109,40,217,0.08)',
};

// ── Graph edge/SVG status colours (intentionally vivid for graph canvas) ───────
const SC = {
  running:  '#f97316',   // orange
  done:     '#22c55e',   // green
  failed:   '#f43f5e',   // red
  pending:  '#d1d5db',   // gray
};


// ── Type metadata ──────────────────────────────────────────────────────────────
const TYPE_META = {
  search:  { icon: '🔍', label: 'Search',  color: '#0369a1', bg: 'rgba(3,105,161,0.07)',   border: 'rgba(3,105,161,0.24)' },
  analyze: { icon: '📊', label: 'Analyze', color: '#7c3aed', bg: 'rgba(124,58,237,0.07)',  border: 'rgba(124,58,237,0.24)' },
  code:    { icon: '💻', label: 'Code',    color: '#0f766e', bg: 'rgba(15,118,110,0.07)',  border: 'rgba(15,118,110,0.24)' },
  write:   { icon: '✍️', label: 'Write',   color: SK.amber,  bg: SK.amberBg,               border: SK.amberBorder },
  file:    { icon: '📄', label: 'File',    color: theme.textSecondary, bg: theme.bgElevated, border: theme.borderStrong },
  skill:   { icon: '⚡', label: 'Skill',   color: SK.terra,  bg: SK.terraBg,               border: SK.terraBorder },
  default: { icon: '⚙️', label: 'Task',   color: SK.amber,  bg: SK.amberBg,               border: SK.amberBorder },
};

const STATUS_META = {
  pending:   { label: '等待中',  color: theme.textMuted, bg: theme.bgElevated, dot: theme.textMuted },
  running:   { label: '执行中',  color: SK.amber,        bg: SK.amberBg,       dot: SK.amber },
  completed: { label: '✓ 完成', color: theme.success,   bg: theme.successBg,  dot: '#22c55e' },
  failed:    { label: '✗ 失败', color: theme.danger,    bg: theme.dangerBg,   dot: '#f43f5e' },
  skipped:   { label: '已跳过',  color: theme.textMuted, bg: theme.bgElevated, dot: theme.textMuted },
};

// ── Topological layout (identical to SwarmGraph) ───────────────────────────────
function computeLayers(tasks) {
  if (!tasks.length) return { layers: [], byId: {} };
  const byId = {};
  tasks.forEach(t => { byId[t.id] = t; });

  const depth = {};
  const children = {};
  const inDeg = {};
  tasks.forEach(t => { inDeg[t.id] = 0; children[t.id] = []; });
  tasks.forEach(t => {
    (t.depends_on || []).forEach(dep => {
      if (byId[dep]) { inDeg[t.id]++; children[dep].push(t.id); }
    });
  });

  const queue = tasks.filter(t => inDeg[t.id] === 0).map(t => t.id);
  queue.forEach(id => { depth[id] = 0; });
  while (queue.length) {
    const id = queue.shift();
    (children[id] || []).forEach(child => {
      depth[child] = Math.max(depth[child] || 0, (depth[id] || 0) + 1);
      if (--inDeg[child] === 0) queue.push(child);
    });
  }

  const layerMap = {};
  tasks.forEach(t => {
    const l = depth[t.id] || 0;
    (layerMap[l] = layerMap[l] || []).push(t.id);
  });

  const maxDepth = Math.max(...Object.keys(layerMap).map(Number));
  const layers = [];
  for (let i = 0; i <= maxDepth; i++) {
    layers.push((layerMap[i] || []).map(id => byId[id]));
  }
  return { layers, byId };
}

// ── Elapsed timers ────────────────────────────────────────────────────────────
function useElapsedTimers(taskStatuses) {
  const startTimes = useRef({});
  const [, setTick] = useState(0);

  useEffect(() => {
    const now = Date.now();
    Object.entries(taskStatuses).forEach(([id, status]) => {
      if (status === 'running' && !startTimes.current[id]) {
        startTimes.current[id] = now;
      }
      if (status !== 'running' && startTimes.current[id] && !startTimes.current[`end_${id}`]) {
        startTimes.current[`end_${id}`] = now;
      }
    });
  }, [taskStatuses]);

  useEffect(() => {
    const anyRunning = Object.values(taskStatuses).some(s => s === 'running');
    if (!anyRunning) return;
    const t = setInterval(() => setTick(n => n + 1), 500);
    return () => clearInterval(t);
  }, [taskStatuses]);

  return useCallback((id) => {
    const start = startTimes.current[id];
    if (!start) return null;
    const end = startTimes.current[`end_${id}`] || Date.now();
    const s = Math.round((end - start) / 1000);
    return s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;
  }, []); // eslint-disable-line
}

// ── SVG edge overlay ──────────────────────────────────────────────────────────
function EdgeOverlay({ layers, taskStatuses, nodeRefs, wrapperRef }) {
  const [svgPaths, setSvgPaths] = useState([]);
  const [svgSize, setSvgSize]   = useState({ w: 600, h: 300 });
  const rafRef = useRef(null);

  const recompute = useCallback(() => {
    if (!wrapperRef.current) return;
    const wRect = wrapperRef.current.getBoundingClientRect();
    const scrollLeft = wrapperRef.current.scrollLeft;
    const scrollTop  = wrapperRef.current.scrollTop;
    let maxX = 0, maxY = 0;
    const paths = [];

    layers.forEach(layer => {
      layer.forEach(task => {
        (task.depends_on || []).forEach(dep => {
          const fromEl = nodeRefs.current[dep];
          const toEl   = nodeRefs.current[task.id];
          if (!fromEl || !toEl) return;
          const fr = fromEl.getBoundingClientRect();
          const tr = toEl.getBoundingClientRect();
          const x1 = fr.left - wRect.left + scrollLeft + fr.width / 2;
          const y1 = fr.bottom - wRect.top  + scrollTop;
          const x2 = tr.left - wRect.left + scrollLeft + tr.width / 2;
          const y2 = tr.top   - wRect.top  + scrollTop;
          const cy = (y1 + y2) / 2;
          maxX = Math.max(maxX, Math.max(x1, x2) + 10);
          maxY = Math.max(maxY, y2 + 10);
          const toSt   = taskStatuses[task.id] || 'pending';
          const fromSt = taskStatuses[dep]      || 'pending';
          const isRunning = toSt === 'running';
          const isDone    = toSt === 'completed' && fromSt === 'completed';
          const isFailed  = toSt === 'failed';
          paths.push({
            key: `${dep}-${task.id}`,
            d: `M ${x1} ${y1} C ${x1} ${cy}, ${x2} ${cy}, ${x2} ${y2}`,
            isRunning, isDone, isFailed,
            color: isFailed ? SC.failed : isDone ? SC.done : isRunning ? SC.running : SC.pending,
            dash: isRunning ? '8 5' : '0',
            opacity: isDone || isRunning ? 1 : 0.5,
            sw: isDone || isRunning ? 2.2 : 1.4,
            marker: isFailed ? 'red' : isDone ? 'green' : isRunning ? 'amber' : 'gray',
          });
        });
      });
    });
    setSvgPaths(paths);
    setSvgSize({ w: Math.max(maxX, 200), h: Math.max(maxY, 100) });
  }, [layers, taskStatuses, nodeRefs, wrapperRef]);

  useEffect(() => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = requestAnimationFrame(recompute);
  });

  return (
    <svg style={{ position: 'absolute', top: 0, left: 0, pointerEvents: 'none', overflow: 'visible', zIndex: 1 }}
      width={svgSize.w} height={svgSize.h}>
      <defs>
        {[['gray',SC.pending],['green',SC.done],['amber',SC.running],['red',SC.failed]].map(([name, fill]) => (
          <marker key={name} id={`sk-arrow-${name}`} markerWidth="9" markerHeight="7" refX="8" refY="3.5" orient="auto">
            <polygon points="0 0, 9 3.5, 0 7" fill={fill} />
          </marker>
        ))}
        <filter id="sk-glow">
          <feGaussianBlur stdDeviation="2.5" result="blur" />
          <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
        </filter>
      </defs>
      {svgPaths.map(p => (
        <g key={p.key}>
          {p.isRunning && (
            <path d={p.d} fill="none" stroke={SK.amber} strokeWidth={8} opacity={0.1} strokeLinecap="round" filter="url(#sk-glow)" />
          )}
          {p.isDone && (
            <path d={p.d} fill="none" stroke={SC.done} strokeWidth={6} opacity={0.08} strokeLinecap="round" />
          )}
          <path d={p.d} fill="none" stroke={p.color} strokeWidth={p.sw}
            strokeDasharray={p.dash} opacity={p.opacity}
            markerEnd={`url(#sk-arrow-${p.marker})`} strokeLinecap="round"
            style={{ transition: 'stroke 0.5s, opacity 0.4s' }}>
            {p.isRunning && (
              <animate attributeName="stroke-dashoffset" from="0" to="-26" dur="0.65s" repeatCount="indefinite" />
            )}
          </path>
        </g>
      ))}
    </svg>
  );
}

// ── Node card ─────────────────────────────────────────────────────────────────
function NodeCard({ task, status, elapsed, isSelected, onSelect, nodeRef }) {
  const st = STATUS_META[status] || STATUS_META.pending;
  const tm = TYPE_META[task.type] || TYPE_META.default;
  const isRunning = status === 'running';
  const isDone    = status === 'completed';
  const isFailed  = status === 'failed';

  return (
    <div ref={nodeRef} onClick={() => onSelect(task.id)} title={task.description}
      style={{
        width: NODE_W, minHeight: NODE_H, borderRadius: 12, cursor: 'pointer',
        border: `1.8px solid ${
          isSelected ? SK.amber :
          isRunning  ? SK.amber :
          isDone     ? SC.done + '66' :
          isFailed   ? SC.failed + '88' :
          theme.border}`,
        background: isRunning
          ? `linear-gradient(135deg,${SK.amberBg},${theme.bgSurface})`
          : isDone   ? `linear-gradient(135deg,${theme.successBg},${theme.bgSurface})`
          : isFailed ? `linear-gradient(135deg,${theme.dangerBg},${theme.bgSurface})`
          : theme.bgSurface,
        boxShadow: isRunning
          ? `0 0 0 4px ${SK.amber}18, 0 4px 18px ${SK.amber}22`
          : isSelected
          ? `0 0 0 3px ${SK.amber}22, 0 4px 14px rgba(0,0,0,0.08)`
          : '0 2px 6px rgba(0,0,0,0.04)',
        position: 'relative', overflow: 'hidden',
        transition: 'border-color 0.3s, box-shadow 0.3s, background 0.3s',
        zIndex: 2, userSelect: 'none',
        display: 'flex', flexDirection: 'column',
      }}>

      {/* Pulse ring for running */}
      {isRunning && (
        <div style={{
          position: 'absolute', inset: -5, borderRadius: 16,
          border: `2px solid ${SK.amber}`, opacity: 0,
          animation: 'skRing 1.9s ease-out infinite',
          pointerEvents: 'none',
        }} />
      )}

      {/* Top strip */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 6,
        padding: '8px 10px 6px',
        borderBottom: `1px solid ${isRunning ? SK.amberBorder : isDone ? '#dcfce755' : '#f5f5f4'}`,
        flexShrink: 0,
      }}>
        <span style={{
          fontSize: theme.fsXs, fontWeight: 700, padding: '2px 7px', borderRadius: 99,
          background: tm.bg, color: tm.color, border: `1px solid ${tm.border}`,
          display: 'flex', alignItems: 'center', gap: 3, letterSpacing: '0.02em',
        }}>
          {tm.icon} {tm.label}
        </span>
        <span style={{
          fontSize: theme.fsXs, fontWeight: 800, color: theme.textMuted, marginLeft: 'auto',
          background: theme.bgElevated, padding: '1px 6px', borderRadius: 6,
        }}>#{task.id}</span>
        <span style={{
          width: 7, height: 7, borderRadius: '50%',
          background: st.dot, flexShrink: 0,
          boxShadow: isRunning ? `0 0 0 3px ${SK.amber}44` : 'none',
          animation: isRunning ? 'skDotPulse 1.3s ease-in-out infinite' : 'none',
        }} />
      </div>

      {/* Description */}
      <div style={{
        padding: '7px 10px 4px', flex: 1,
        fontSize: theme.fsSm, fontWeight: 600, color: theme.textPrimary,
        lineHeight: 1.45, overflow: 'hidden',
        display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical',
      }}>
        {task.description}
      </div>

      {/* Footer */}
      <div style={{ padding: '4px 10px 8px', display: 'flex', alignItems: 'center', gap: 4, flexWrap: 'wrap', flexShrink: 0 }}>
        {task.skill_hint && (
          <span style={{
            fontSize: theme.fsXs, padding: '1px 6px', borderRadius: 99,
            background: SK.violetBg, color: SK.violet,
            border: `1px solid ${SK.violetBg.replace('0.08', '0.22')}`,
          }}>⚡ {task.skill_hint}</span>
        )}
        <span style={{
          fontSize: theme.fsXs, fontWeight: 700, marginLeft: 'auto',
          color: isDone ? theme.success : isRunning ? SK.amber : theme.textMuted,
        }}>
          {elapsed
            ? `${isDone ? '✓ ' : isRunning ? '⏱ ' : ''}${elapsed}`
            : task.estimated_seconds > 0
            ? `~${task.estimated_seconds >= 60 ? `${Math.round(task.estimated_seconds / 60)}m` : `${task.estimated_seconds}s`}`
            : ''}
        </span>
      </div>

      {/* Bottom progress bar */}
      <div style={{
        position: 'absolute', bottom: 0, left: 0, right: 0, height: 3,
        borderRadius: '0 0 10px 10px', overflow: 'hidden', background: theme.borderLight,
      }}>
        <div style={{
          height: '100%',
          width: isDone ? '100%' : isRunning ? '60%' : isFailed ? '100%' : '0%',
          background: isDone ? SC.done : isRunning ? SC.running : isFailed ? SC.failed : 'transparent',
          borderRadius: '0 0 10px 10px',
          transition: 'width 0.8s cubic-bezier(0.34,1.56,0.64,1), background 0.4s',
          animation: isRunning ? 'skProgressPulse 2s ease-in-out infinite' : 'none',
        }} />
      </div>
    </div>
  );
}

// ── Skill pills row ────────────────────────────────────────────────────────────
// skillSkills: [{ name, status }]  status = 'injected'|'active'|'done'
function SkillsRow({ skillSkills, taskStatuses }) {
  if (!skillSkills.length) return null;

  // A skill is "active" if any currently-running task mentions it as skill_hint
  const activeSkills = new Set(
    Object.entries(taskStatuses)
      .filter(([, s]) => s === 'running')
      .map(([id]) => id)  // task ids running — we'll just pulse all skills when anything runs
  );
  const anyRunning = Object.values(taskStatuses).some(s => s === 'running');
  const allDone    = Object.values(taskStatuses).length > 0 &&
                     Object.values(taskStatuses).every(s => s === 'completed' || s === 'skipped');

  return (
    <div style={{
      padding: '8px 16px',
      background: theme.bgElevated,
      borderBottom: `1px solid ${theme.border}`,
      display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap',
    }}>
      <span style={{
        fontSize: theme.fsXs, fontWeight: 700, color: theme.textMuted,
        letterSpacing: '0.07em', textTransform: 'uppercase', flexShrink: 0,
      }}>⚡ Skills</span>

      {skillSkills.map(sk => {
        const isDone    = allDone;
        const isActive  = anyRunning;
        const color     = isDone ? theme.success : isActive ? SK.amber : SK.terra;
        const bg        = isDone ? theme.successBg : isActive ? SK.amberBg : SK.terraBg;
        const border    = isDone ? theme.successBorder : isActive ? SK.amberBorder : SK.terraBorder;

        return (
          <div key={sk.name} style={{
            display: 'flex', alignItems: 'center', gap: 5,
            padding: '3px 10px', borderRadius: 99,
            background: bg, border: `1px solid ${border}`,
            fontSize: theme.fsSm, fontWeight: 700, color,
            transition: 'all 0.4s',
          }}>
            <span style={{
              width: 6, height: 6, borderRadius: '50%', background: color, flexShrink: 0,
              animation: isActive && !isDone ? 'skDotPulse 1.3s ease-in-out infinite' : 'none',
            }} />
            {sk.name}
            <span style={{
              fontSize: theme.fsXs, fontWeight: 400, color, opacity: 0.7,
              fontStyle: 'italic',
            }}>
              {isDone ? '完成' : isActive ? '执行中' : '已注入'}
            </span>
          </div>
        );
      })}
    </div>
  );
}

// ── Stats header ──────────────────────────────────────────────────────────────
function StatsHeader({ tasks, taskStatuses, skillSkills, layers }) {
  const counts = { pending: 0, running: 0, completed: 0, failed: 0 };
  tasks.forEach(t => { counts[taskStatuses[t.id] || 'pending']++; });
  const pct = tasks.length ? Math.round((counts.completed / tasks.length) * 100) : 0;

  return (
    <div style={{
      padding: '14px 18px 11px',
      background: `linear-gradient(135deg, ${theme.bgElevated} 0%, ${theme.bgSurface} 100%)`,
      borderBottom: `1px solid ${theme.border}`,
      borderLeft: `3px solid ${SK.amber}`,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 11 }}>
        {/* Icon */}
        <div style={{
          width: 36, height: 36, borderRadius: 10, flexShrink: 0,
          background: `linear-gradient(135deg, ${SK.amber}, ${SK.terra})`,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          fontSize: theme.fsXl, boxShadow: `0 2px 14px ${SK.amber}55`,
        }}>⚡</div>

        {/* Title */}
        <div>
          <div style={{ fontSize: theme.fsLg, fontWeight: 800, color: theme.textPrimary, letterSpacing: '-0.01em' }}>
            NexusFlow · Skill 执行图
          </div>
          <div style={{ fontSize: theme.fsSm, color: SK.amber, marginTop: 2 }}>
            {skillSkills.length} 个 Skill &nbsp;·&nbsp;
            {tasks.length} 个任务 &nbsp;·&nbsp;
            {layers.length} 层
          </div>
        </div>

        {/* Pct */}
        <div style={{ marginLeft: 'auto', textAlign: 'right' }}>
          <div style={{
            fontSize: 26, fontWeight: 900, lineHeight: 1,
            color: counts.failed > 0 ? theme.danger
              : counts.completed === tasks.length && tasks.length > 0 ? theme.success
              : SK.amber,
          }}>{pct}%</div>
          <div style={{
            fontSize: theme.fsXs, color: theme.textMuted, fontWeight: 600,
            textTransform: 'uppercase', letterSpacing: '0.06em', marginTop: 2,
          }}>完成度</div>
        </div>
      </div>

      {/* Progress track */}
      <div style={{ height: 6, background: theme.border, borderRadius: 99, overflow: 'hidden', marginBottom: 10 }}>
        <div style={{
          height: '100%', borderRadius: 99,
          background: counts.failed > 0
            ? `linear-gradient(90deg, ${SC.running} 70%, ${SC.failed})`
            : `linear-gradient(90deg, ${SC.running}, ${SC.done})`,
          width: `${pct}%`, minWidth: pct > 0 ? 6 : 0,
          transition: 'width 0.6s cubic-bezier(0.34,1.56,0.64,1)',
        }} />
      </div>

      {/* Status pills */}
      <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap' }}>
        {[
          { key: 'pending',   label: '等待',  color: theme.textMuted, bg: theme.bgElevated },
          { key: 'running',   label: '执行中', color: SK.amber,        bg: SK.amberBg },
          { key: 'completed', label: '完成',  color: theme.success,   bg: theme.successBg },
          { key: 'failed',    label: '失败',  color: theme.danger,    bg: theme.dangerBg },
        ].filter(s => counts[s.key] > 0).map(s => (
          <span key={s.key} style={{
            display: 'inline-flex', alignItems: 'center', gap: 5,
            padding: '3px 10px', borderRadius: 99,
            background: s.bg, border: `1px solid ${s.color}44`,
            fontSize: theme.fsSm, fontWeight: 700, color: s.color,
          }}>
            <span style={{
              width: 6, height: 6, borderRadius: '50%', background: s.color,
              animation: s.key === 'running' ? 'skDotPulse 1.3s infinite' : 'none',
            }} />
            {counts[s.key]} {s.label}
          </span>
        ))}
      </div>
    </div>
  );
}

// ── Layer sparkline ───────────────────────────────────────────────────────────
function LayerSparkline({ layer, taskStatuses }) {
  const total = layer.length;
  const done  = layer.filter(t => taskStatuses[t.id] === 'completed').length;
  const run   = layer.filter(t => taskStatuses[t.id] === 'running').length;
  const fail  = layer.filter(t => taskStatuses[t.id] === 'failed').length;
  const pct   = total ? Math.round((done / total) * 100) : 0;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
      <div style={{ width: 32, height: 4, background: theme.border, borderRadius: 99, overflow: 'hidden' }}>
        <div style={{
          height: '100%', width: pct + '%', borderRadius: 99,
          background: fail > 0 ? SC.failed : run > 0 ? SC.running : done === total ? SC.done : theme.textMuted,
          transition: 'width 0.5s',
        }} />
      </div>
      <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>{pct}%</span>
    </div>
  );
}

// ── Execution path breadcrumb ─────────────────────────────────────────────────
function ExecPath({ layers, taskStatuses }) {
  return (
    <div style={{
      padding: '8px 18px', background: theme.bgElevated,
      borderBottom: `1px solid ${theme.border}`,
      display: 'flex', alignItems: 'center', gap: 5,
      overflowX: 'auto', flexShrink: 0,
    }}>
      <span style={{
        fontSize: theme.fsXs, fontWeight: 700, color: theme.textMuted,
        letterSpacing: '0.07em', textTransform: 'uppercase', flexShrink: 0, marginRight: 3,
      }}>执行路径</span>

      {layers.map((layer, i) => {
        const allDone = layer.every(t => taskStatuses[t.id] === 'completed');
        const anyRun  = layer.some(t  => taskStatuses[t.id] === 'running');
        const anyFail = layer.some(t  => taskStatuses[t.id] === 'failed');
        const c = anyFail ? SC.failed : allDone ? SC.done : anyRun ? SC.running : theme.textMuted;

        return (
          <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
            {i > 0 && (
              <svg width="22" height="10" style={{ flexShrink: 0 }}>
                <defs>
                  <marker id={`sk-arc-${i}`} markerWidth="6" markerHeight="5" refX="5" refY="2.5" orient="auto">
                    <polygon points="0 0, 6 2.5, 0 5" fill={c} />
                  </marker>
                </defs>
                <line x1="0" y1="5" x2="15" y2="5" stroke={c} strokeWidth="1.5" markerEnd={`url(#sk-arc-${i})`} />
              </svg>
            )}
            <div style={{
              padding: '3px 9px', borderRadius: 99, fontSize: theme.fsXs, fontWeight: 700,
              background: anyFail ? theme.dangerBg : allDone ? theme.successBg : anyRun ? SK.amberBg : theme.bgSurface,
              color: c, border: `1px solid ${c}44`,
              display: 'flex', alignItems: 'center', gap: 5, flexShrink: 0,
            }}>
              <span>{layer.length > 1
                ? `⫿ ${layer.length}×`
                : (layer[0]
                  ? (TYPE_META[layer[0].type] || TYPE_META.default).icon + ' ' +
                    (layer[0].description?.split(' ').slice(0, 2).join(' ') || '')
                  : '⚙️')}
              </span>
              <LayerSparkline layer={layer} taskStatuses={taskStatuses} />
            </div>
          </div>
        );
      })}

      {/* Output endpoint */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
        <svg width="22" height="10">
          <line x1="0" y1="5" x2="22" y2="5" stroke={SK.amber} strokeWidth="1.5" strokeDasharray="4 2" />
        </svg>
        <div style={{
          padding: '3px 9px', borderRadius: 99, fontSize: theme.fsXs, fontWeight: 700,
          background: SK.amberBg, color: SK.amber, border: `1px solid ${SK.amberBorder}`, flexShrink: 0,
        }}>⚡ 输出</div>
      </div>
    </div>
  );
}

// ── Result detail panel ───────────────────────────────────────────────────────
function ResultPanel({ taskId, tasks, taskStatuses, taskResults, onClose }) {
  const task = tasks.find(t => t.id === taskId);
  if (!task) return null;
  const status = taskStatuses[taskId] || 'pending';
  const result = taskResults[taskId];
  const st = STATUS_META[status] || STATUS_META.pending;
  const tm = TYPE_META[task.type] || TYPE_META.default;

  return (
    <div style={{
      margin: '8px 16px 12px',
      border: `1.5px solid ${st.dot}44`,
      borderRadius: 12, background: theme.bgMsgAI,
      boxShadow: '0 4px 20px rgba(0,0,0,0.07)',
      overflow: 'hidden',
      animation: 'skSlideDown 0.2s ease',
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8, padding: '10px 14px',
        background: `linear-gradient(135deg,${st.dot}0f,${st.dot}06)`,
        borderBottom: `1px solid ${st.dot}33`,
      }}>
        <span style={{ fontSize: theme.fsLg }}>{tm.icon}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{
            fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
          }}>
            Task #{task.id} — {task.description}
          </div>
          {task.depends_on?.length > 0 && (
            <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 2 }}>
              依赖: {task.depends_on.map(d => `#${d}`).join(', ')}
            </div>
          )}
        </div>
        <span style={{
          fontSize: theme.fsSm, fontWeight: 700, padding: '3px 10px', borderRadius: 99,
          background: st.bg, color: st.color, border: `1px solid ${st.dot}55`, flexShrink: 0,
        }}>{st.label}</span>
        <button onClick={onClose} style={{
          background: 'none', border: 'none', cursor: 'pointer',
          color: theme.textMuted, fontSize: 20, lineHeight: 1, padding: '0 4px', flexShrink: 0,
        }}>×</button>
      </div>

      <div style={{ padding: '10px 14px' }}>
        {result ? (
          <pre style={{
            fontSize: theme.fsSm, color: theme.textSecondary, whiteSpace: 'pre-wrap',
            background: theme.bgElevated, borderRadius: 8, padding: '10px 12px',
            border: `1px solid ${theme.border}`, maxHeight: 220, overflowY: 'auto',
            margin: 0, fontFamily: theme.fontMono, lineHeight: 1.6,
          }}>{typeof result === 'string' ? result : JSON.stringify(result, null, 2)}</pre>
        ) : (
          <div style={{ fontSize: theme.fsSm, color: theme.textMuted, fontStyle: 'italic', padding: '6px 0' }}>
            {status === 'pending'  ? '任务尚未开始…'
            : status === 'running' ? '⏳ 正在执行中，请稍候…'
            : '暂无输出结果。'}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Main export ───────────────────────────────────────────────────────────────
export function SkillGraph({ tasks = [], taskStatuses = {}, taskResults = {}, skillSkills = [] }) {
  const [selectedId, setSelectedId] = useState(null);
  const [expanded,   setExpanded]   = useState(false);
  const nodeRefs   = useRef({});
  const wrapperRef = useRef(null);
  const getElapsed = useElapsedTimers(taskStatuses);

  const { layers } = useMemo(() => computeLayers(tasks), [tasks]);

  useEffect(() => {
    if (layers.length >= ROWS_PER_VIEWPORT + 1) setExpanded(true);
  }, [layers.length]);

  useEffect(() => {
    if (selectedId && !tasks.find(t => t.id === selectedId)) setSelectedId(null);
  }, [tasks, selectedId]);

  const handleSelect = useCallback((id) => {
    setSelectedId(prev => prev === id ? null : id);
  }, []);

  // Show graph when we have skills OR tasks
  if (skillSkills.length === 0 && tasks.length === 0) return null;

  const layerH     = NODE_H + H_GAP;
  const fullH      = layers.length * layerH + layerH + PAD_Y * 2;
  const collapsedH = Math.min(fullH, ROWS_PER_VIEWPORT * layerH + PAD_Y * 2);
  const canvasH    = expanded ? fullH + 40 : collapsedH;

  return (
    <div style={{
      background: theme.bgMsgAI, border: `1.5px solid ${theme.border}`,
      borderRadius: 16, overflow: 'hidden',
      fontFamily: theme.fontSans,
      boxShadow: '0 4px 28px rgba(0,0,0,0.07)',
    }}>
      <style>{`
        @keyframes skRing {
          0%   { transform: scale(1);    opacity: 0.6; }
          100% { transform: scale(1.22); opacity: 0; }
        }
        @keyframes skDotPulse {
          0%,100% { opacity: 1; }
          50%     { opacity: 0.4; }
        }
        @keyframes skSlideDown {
          from { opacity: 0; transform: translateY(-6px); }
          to   { opacity: 1; transform: translateY(0); }
        }
        @keyframes skProgressPulse {
          0%,100% { width: 55%; opacity: 1; }
          50%     { width: 75%; opacity: 0.8; }
        }
      `}</style>

      {/* Header */}
      <StatsHeader
        tasks={tasks}
        taskStatuses={taskStatuses}
        skillSkills={skillSkills}
        layers={layers}
      />

      {/* Skills row */}
      <SkillsRow skillSkills={skillSkills} taskStatuses={taskStatuses} />

      {/* Breadcrumb — only once tasks exist */}
      {layers.length > 0 && (
        <ExecPath layers={layers} taskStatuses={taskStatuses} />
      )}

      {/* Canvas */}
      {tasks.length > 0 && (
        <div
          ref={wrapperRef}
          style={{
            overflowX: 'auto', overflowY: 'auto',
            padding: `${PAD_Y}px ${PAD_X}px`,
            background: theme.bg,
            position: 'relative', minHeight: MIN_CANVAS_H,
            height: canvasH,
            transition: 'height 0.35s cubic-bezier(0.4,0,0.2,1)',
          }}
        >
          <EdgeOverlay layers={layers} taskStatuses={taskStatuses} nodeRefs={nodeRefs} wrapperRef={wrapperRef} />

          <div style={{
            display: 'flex', flexDirection: 'column', gap: H_GAP, alignItems: 'center',
            position: 'relative', zIndex: 2,
          }}>
            {layers.map((layer, i) => {
              const allDone = layer.every(t => taskStatuses[t.id] === 'completed');
              const anyRun  = layer.some(t  => taskStatuses[t.id] === 'running');
              const colColor = anyRun ? SK.amber : allDone ? theme.success : theme.textMuted;

              return (
                <div key={i} style={{ display: 'flex', flexDirection: 'row', alignItems: 'center', gap: V_GAP }}>
                  {/* Row label */}
                  <div style={{
                    marginRight: 6, display: 'flex', flexDirection: 'column', alignItems: 'center',
                    gap: 4, minWidth: 44,
                  }}>
                    <div style={{
                      fontSize: theme.fsXs, fontWeight: 800, letterSpacing: '0.08em',
                      textTransform: 'uppercase', color: colColor, textAlign: 'center',
                    }}>{i === 0 ? '起点' : `第 ${i + 1} 层`}</div>
                    {layer.length > 1 && (
                      <div style={{
                        fontSize: theme.fsXs, padding: '2px 6px', borderRadius: 99,
                        fontWeight: 700, color: colColor,
                        background: anyRun ? SK.amberBg : allDone ? theme.successBg : theme.bgElevated,
                        border: `1px solid ${colColor}44`, textAlign: 'center',
                      }}>⫿ {layer.length}</div>
                    )}
                  </div>

                  {/* Node cards */}
                  <div style={{ display: 'flex', flexDirection: 'row', gap: V_GAP }}>
                    {layer.map(task => (
                      <NodeCard
                        key={task.id}
                        task={task}
                        status={taskStatuses[task.id] || 'pending'}
                        elapsed={getElapsed(task.id)}
                        isSelected={selectedId === task.id}
                        onSelect={handleSelect}
                        nodeRef={el => { nodeRefs.current[task.id] = el; }}
                      />
                    ))}
                  </div>
                </div>
              );
            })}

            {/* Output synthesizer */}
            <div style={{
              display: 'flex', flexDirection: 'row', alignItems: 'center',
              justifyContent: 'center', gap: 10,
            }}>
              <div style={{
                fontSize: theme.fsXs, fontWeight: 800, letterSpacing: '0.08em',
                textTransform: 'uppercase', color: theme.textMuted,
                minWidth: 44, textAlign: 'right',
              }}>输出</div>
              <div style={{
                width: 72, height: NODE_H, borderRadius: 12,
                background: `linear-gradient(135deg,${SK.amber}16,${SK.amber}06)`,
                border: `1.8px dashed ${SK.amber}66`,
                display: 'flex', flexDirection: 'column',
                alignItems: 'center', justifyContent: 'center', gap: 5,
              }}>
                <span style={{ fontSize: 20 }}>⚡</span>
                <span style={{ fontSize: theme.fsXs, fontWeight: 700, color: SK.amber, letterSpacing: '0.04em' }}>
                  输出
                </span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Result detail panel */}
      {selectedId && (
        <ResultPanel
          taskId={selectedId}
          tasks={tasks}
          taskStatuses={taskStatuses}
          taskResults={taskResults}
          onClose={() => setSelectedId(null)}
        />
      )}

      {/* Expand/collapse toggle */}
      {tasks.length > 0 && fullH > collapsedH && (
        <div style={{
          display: 'flex', justifyContent: 'center',
          padding: '8px 0',
          borderTop: `1px solid ${theme.border}`,
          background: theme.bgSurface,
        }}>
          <button
            onClick={() => setExpanded(e => !e)}
            style={{
              background: 'none', border: `1px solid ${theme.border}`,
              borderRadius: 99, padding: '4px 18px',
              fontSize: theme.fsSm, fontWeight: 700, cursor: 'pointer',
              color: theme.textSecondary, fontFamily: 'inherit',
              display: 'flex', alignItems: 'center', gap: 5,
              transition: 'all 0.15s',
            }}
            onMouseEnter={e => { e.currentTarget.style.background = theme.bgHover; e.currentTarget.style.color = theme.textPrimary; }}
            onMouseLeave={e => { e.currentTarget.style.background = 'none'; e.currentTarget.style.color = theme.textSecondary; }}
          >
            {expanded
              ? <><span style={{ fontSize: theme.fsXs }}>▲</span> 收起视图</>
              : <><span style={{ fontSize: theme.fsXs }}>▼</span> 展开所有 {tasks.length} 个任务</>}
          </button>
        </div>
      )}
    </div>
  );
}
