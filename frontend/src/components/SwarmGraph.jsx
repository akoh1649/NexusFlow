/**
 * SwarmGraph — Real-time DAG architecture visualizer for Swarm mode.
 *
 * Design: Hybrid HTML nodes + SVG edges (industry-standard approach).
 *   • HTML node cards: rich content, animations, hover states
 *   • SVG overlay: animated bezier edges with directional arrows
 *
 * Layout: Topological layer columns, left→right, parallel nodes stacked.
 *
 * Features:
 *   • Dark stats header with progress bar + status pills
 *   • Architecture breadcrumb with execution path
 *   • Layer columns with "N parallel" badges
 *   • Rich node cards: type, description, timing, skill hints, live timer
 *   • Animated pulse ring for running nodes
 *   • Edge color transitions: gray → orange (running) → green (done)
 *   • Animated dash-stroke on active edges
 *   • Click node to expand result panel inline
 *   • Synthesizer endpoint node on right
 *   • Fully responsive with horizontal scroll
 */
import { useMemo, useEffect, useRef, useState, useCallback } from 'react';
import { theme } from '../theme';

// ── Layout constants ───────────────────────────────────────────────────────────
const NODE_W  = 200;
const NODE_H  = 90;
const H_GAP   = 80;   // more vertical space between layers
const V_GAP   = 14;
const PAD_Y   = 20;
const PAD_X   = 20;
const MIN_CANVAS_H = 200;   // minimum canvas height
const ROWS_PER_VIEWPORT = 4; // layers visible without scrolling

// ── Metadata ───────────────────────────────────────────────────────────────────
const TYPE_META = {
  search:  { icon: '🔍', label: 'Search',  color: '#0369a1', bg: 'rgba(3,105,161,0.07)',   border: 'rgba(3,105,161,0.24)' },
  analyze: { icon: '📊', label: 'Analyze', color: '#7c3aed', bg: 'rgba(124,58,237,0.07)',  border: 'rgba(124,58,237,0.24)' },
  code:    { icon: '💻', label: 'Code',    color: '#0f766e', bg: 'rgba(15,118,110,0.07)',  border: 'rgba(15,118,110,0.24)' },
  write:   { icon: '✍️', label: 'Write',   color: '#b45309', bg: 'rgba(180,83,9,0.07)',    border: 'rgba(180,83,9,0.24)' },
  mcp:     { icon: '🔌', label: 'MCP',     color: '#6b21a8', bg: 'rgba(107,33,168,0.07)',  border: 'rgba(107,33,168,0.24)' },
  skill:   { icon: '⚡', label: 'Skill',   color: '#9a3412', bg: 'rgba(154,52,18,0.07)',   border: 'rgba(154,52,18,0.24)' },
  file:    { icon: '📄', label: 'File',    color: theme.textSecondary, bg: theme.bgElevated, border: theme.borderStrong },
  default: { icon: '⚙️', label: 'Task',   color: '#1d4ed8', bg: 'rgba(29,78,216,0.07)',   border: 'rgba(29,78,216,0.24)' },
};

const STATUS_META = {
  pending:   { label: '等待中',  color: theme.textMuted, bg: theme.bgElevated,  dot: theme.textMuted },
  running:   { label: '执行中',  color: theme.yellow,    bg: theme.warningBg,   dot: '#f97316' },
  completed: { label: '✓ 完成', color: theme.success,   bg: theme.successBg,   dot: '#22c55e' },
  failed:    { label: '✗ 失败', color: theme.danger,    bg: theme.dangerBg,    dot: '#f43f5e' },
  skipped:   { label: '已跳过',  color: theme.textMuted, bg: theme.bgElevated,  dot: theme.textMuted },
};

// ── Graph edge/SVG status colours (intentionally vivid for graph canvas) ───────
const SC = {
  running:  '#f97316',   // orange
  done:     '#22c55e',   // green
  failed:   '#f43f5e',   // red
  pending:  '#d1d5db',   // gray
};

// ── Topological layout ─────────────────────────────────────────────────────────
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

// ── Elapsed timer ──────────────────────────────────────────────────────────────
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
    const timer = setInterval(() => setTick(t => t + 1), 500);
    return () => clearInterval(timer);
  }, [taskStatuses]);

  return useCallback((taskId) => {
    const start = startTimes.current[taskId];
    if (!start) return null;
    const end = startTimes.current[`end_${taskId}`] || Date.now();
    const s = Math.round((end - start) / 1000);
    return s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;
  }, []); // eslint-disable-line
}

// ── Edge overlay (SVG, absolute positioned) ────────────────────────────────────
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

          // Vertical layout: edge exits from bottom-centre of source, enters top-centre of dest
          const x1 = fr.left - wRect.left + scrollLeft + fr.width  / 2;
          const y1 = fr.bottom - wRect.top  + scrollTop;
          const x2 = tr.left - wRect.left + scrollLeft + tr.width  / 2;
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
            marker: isFailed ? 'red' : isDone ? 'green' : isRunning ? 'orange' : 'gray',
          });
        });
      });
    });

    setSvgPaths(paths);
    setSvgSize({ w: Math.max(maxX, 200), h: Math.max(maxY, 100) });
  }, [layers, taskStatuses, nodeRefs, wrapperRef]);

  // Recompute on every render tick (positions may shift on scroll/resize)
  useEffect(() => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    rafRef.current = requestAnimationFrame(recompute);
  });

  return (
    <svg
      style={{
        position: 'absolute', top: 0, left: 0, pointerEvents: 'none',
        overflow: 'visible', zIndex: 1,
      }}
      width={svgSize.w} height={svgSize.h}
    >
      <defs>
        {['gray', 'green', 'orange', 'red'].map(name => {
          const fill = name === 'gray' ? SC.pending : name === 'green' ? SC.done
            : name === 'orange' ? SC.running : SC.failed;
          return (
            <marker key={name} id={`sg-arrow-${name}`}
              markerWidth="9" markerHeight="7" refX="8" refY="3.5" orient="auto">
              <polygon points="0 0, 9 3.5, 0 7" fill={fill} />
            </marker>
          );
        })}
        <filter id="sg-glow">
          <feGaussianBlur stdDeviation="2.5" result="blur" />
          <feMerge><feMergeNode in="blur" /><feMergeNode in="SourceGraphic" /></feMerge>
        </filter>
      </defs>

      {svgPaths.map(p => (
        <g key={p.key}>
          {p.isRunning && (
            <path d={p.d} fill="none" stroke={SC.running} strokeWidth={8}
              opacity={0.1} strokeLinecap="round" filter="url(#sg-glow)" />
          )}
          {p.isDone && (
            <path d={p.d} fill="none" stroke={SC.done} strokeWidth={6}
              opacity={0.08} strokeLinecap="round" />
          )}
          <path
            d={p.d} fill="none"
            stroke={p.color} strokeWidth={p.sw}
            strokeDasharray={p.dash}
            opacity={p.opacity}
            markerEnd={`url(#sg-arrow-${p.marker})`}
            strokeLinecap="round"
            style={{ transition: 'stroke 0.5s, opacity 0.4s' }}
          >
            {p.isRunning && (
              <animate attributeName="stroke-dashoffset"
                from="0" to="-26" dur="0.65s" repeatCount="indefinite" />
            )}
          </path>
        </g>
      ))}
    </svg>
  );
}

// ── Node Card ──────────────────────────────────────────────────────────────────
function NodeCard({ task, status, elapsed, isSelected, onSelect, nodeRef }) {
  const st = STATUS_META[status] || STATUS_META.pending;
  const tm = TYPE_META[task.type] || TYPE_META.default;
  const isRunning = status === 'running';
  const isDone    = status === 'completed';
  const isFailed  = status === 'failed';

  return (
    <div
      ref={nodeRef}
      onClick={() => onSelect(task.id)}
      title={task.description}
      style={{
        width: NODE_W, minHeight: NODE_H,
        borderRadius: 12, cursor: 'pointer',
        border: `1.8px solid ${
          isSelected ? theme.accent :
          isRunning  ? SC.running   :
          isDone     ? SC.done + '66' :
          isFailed   ? SC.failed + '88' :
          theme.border
        }`,
        background: isRunning ? `linear-gradient(135deg,${theme.warningBg},${theme.bgSurface})`
          : isDone    ? `linear-gradient(135deg,${theme.successBg},${theme.bgSurface})`
          : isFailed  ? `linear-gradient(135deg,${theme.dangerBg},${theme.bgSurface})`
          : theme.bgSurface,
        boxShadow: isRunning
          ? `0 0 0 4px ${SC.running}18, 0 4px 18px rgba(249,115,22,0.14)`
          : isSelected
          ? `0 0 0 3px ${theme.accent}22, 0 4px 14px rgba(0,0,0,0.1)`
          : `0 2px 6px rgba(0,0,0,0.05)`,
        position: 'relative', overflow: 'hidden',
        transition: 'border-color 0.3s, box-shadow 0.3s, background 0.3s',
        zIndex: 2,
        userSelect: 'none',
        display: 'flex', flexDirection: 'column',
      }}
    >
      {/* Animated ring for running */}
      {isRunning && (
        <div style={{
          position: 'absolute', inset: -5, borderRadius: 16,
          border: `2px solid ${SC.running}`, opacity: 0,
          animation: 'sgRing 1.9s ease-out infinite',
          pointerEvents: 'none',
        }} />
      )}

      {/* Top strip: type + id + status dot */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 6,
        padding: '8px 10px 6px',
        borderBottom: `1px solid ${
          isRunning ? SC.running + '22' : isDone ? SC.done + '22' : theme.bgSurface
        }`,
        flexShrink: 0,
      }}>
        <span style={{
          fontSize: theme.fsXs, fontWeight: 700, padding: '2px 7px', borderRadius: 99,
          background: tm.bg, color: tm.color,
          border: `1px solid ${tm.border}`,
          display: 'flex', alignItems: 'center', gap: 3,
          letterSpacing: '0.02em',
        }}>
          {tm.icon} {tm.label}
        </span>
        <span style={{
          fontSize: theme.fsXs, fontWeight: 800, color: theme.textMuted, marginLeft: 'auto',
          background: theme.bgElevated, padding: '1px 6px', borderRadius: 6,
        }}>
          #{task.id}
        </span>
        <span style={{
          width: 7, height: 7, borderRadius: '50%',
          background: st.dot, flexShrink: 0,
          boxShadow: isRunning ? `0 0 0 3px ${st.dot}44` : 'none',
          animation: isRunning ? 'sgDotPulse 1.3s ease-in-out infinite' : 'none',
        }} />
      </div>

      {/* Description */}
      <div style={{
        padding: '7px 10px 4px', flex: 1,
        fontSize: theme.fsSm, fontWeight: 600, color: theme.textPrimary,
        lineHeight: 1.45, overflow: 'hidden',
        display: '-webkit-box',
        WebkitLineClamp: 2, WebkitBoxOrient: 'vertical',
      }}>
        {task.description}
      </div>

      {/* Footer: hints + timing */}
      <div style={{
        padding: '4px 10px 8px',
        display: 'flex', alignItems: 'center', gap: 4,
        flexWrap: 'wrap', flexShrink: 0,
      }}>
        {task.skill_hint && (
          <span style={{
            fontSize: theme.fsXs, padding: '1px 6px', borderRadius: 99,
            background: 'rgba(109,40,217,0.08)', color: theme.violet, border: `1px solid rgba(109,40,217,0.22)`,
          }}>⚡ {task.skill_hint}</span>
        )}
        {(task.tool_hints || []).slice(0, 1).map(h => (
          <span key={h} style={{
            fontSize: theme.fsXs, padding: '1px 6px', borderRadius: 99,
            background: theme.accentDim, color: theme.textAccent, border: `1px solid ${theme.accentBorder}`,
          }}>🔧 {h}</span>
        ))}
        <span style={{
          fontSize: theme.fsXs, fontWeight: 700, marginLeft: 'auto',
          color: isDone ? theme.success : isRunning ? theme.yellow : theme.textMuted,
        }}>
          {elapsed
            ? `${isDone ? '✓ ' : isRunning ? '⏱ ' : ''}${elapsed}`
            : task.estimated_seconds > 0
            ? `~${task.estimated_seconds >= 60
                ? `${Math.round(task.estimated_seconds / 60)}m`
                : `${task.estimated_seconds}s`}`
            : ''}
        </span>
      </div>

      {/* Bottom elapsed progress bar */}
      <div style={{
        position: 'absolute', bottom: 0, left: 0, right: 0, height: 3,
        borderRadius: '0 0 10px 10px', overflow: 'hidden',
        background: theme.borderLight,
      }}>
        <div style={{
          height: '100%',
          width: isDone ? '100%' : isRunning ? '60%' : isFailed ? '100%' : '0%',
          background: isDone ? SC.done : isRunning ? SC.running : isFailed ? SC.failed : 'transparent',
          borderRadius: '0 0 10px 10px',
          transition: 'width 0.8s cubic-bezier(0.34,1.56,0.64,1), background 0.4s',
          animation: isRunning ? 'sgProgressPulse 2s ease-in-out infinite' : 'none',
        }} />
      </div>
    </div>
  );
}

// ── Stats Header (dark) ────────────────────────────────────────────────────────
function StatsHeader({ tasks, taskStatuses, layers }) {
  const counts = { pending: 0, running: 0, completed: 0, failed: 0, skipped: 0 };
  tasks.forEach(t => { counts[taskStatuses[t.id] || 'pending']++; });
  const pct = tasks.length ? Math.round((counts.completed / tasks.length) * 100) : 0;
  const parallelMax = Math.max(...layers.map(l => l.length), 1);

  return (
    <div style={{
      padding: '14px 18px 11px',
      background: `linear-gradient(135deg, ${theme.bgElevated} 0%, ${theme.bgSurface} 100%)`,
      borderBottom: `1px solid ${theme.border}`,
      borderLeft: `3px solid ${theme.accent}`,
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12, marginBottom: 11,
      }}>
        <div style={{
          width: 36, height: 36, borderRadius: 10, flexShrink: 0,
          background: `linear-gradient(135deg, ${theme.accent}, ${theme.accentLight})`,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          fontSize: theme.fsXl, boxShadow: '0 2px 14px #3b82f655',
        }}>🌐</div>

        <div>
          <div style={{ fontSize: theme.fsLg, fontWeight: 800, color: theme.textPrimary,
            letterSpacing: '-0.01em' }}>
            NexusFlow · Swarm 执行图
          </div>
          <div style={{ fontSize: theme.fsSm, color: theme.textAccent, marginTop: 2 }}>
            {tasks.length} 个 Agent &nbsp;·&nbsp; {layers.length} 层 &nbsp;·&nbsp; 最大 {parallelMax} 并发
          </div>
        </div>

        <div style={{ marginLeft: 'auto', textAlign: 'right' }}>
          <div style={{
            fontSize: 26, fontWeight: 900, lineHeight: 1,
            color: counts.failed > 0 ? theme.danger
              : counts.completed === tasks.length ? theme.success
              : theme.textAccent,
          }}>{pct}%</div>
          <div style={{ fontSize: theme.fsXs, color: theme.textMuted, fontWeight: 600,
            textTransform: 'uppercase', letterSpacing: '0.06em', marginTop: 2 }}>
            完成度
          </div>
        </div>
      </div>

      {/* Progress track */}
      <div style={{
        height: 6, background: theme.border, borderRadius: 99,
        overflow: 'hidden', marginBottom: 10,
      }}>
        <div style={{
          height: '100%', borderRadius: 99,
          background: counts.failed > 0
            ? `linear-gradient(90deg, ${SC.done} 70%, ${SC.failed})`
            : `linear-gradient(90deg, ${theme.accent}, ${SC.done})`,
          width: `${pct}%`, minWidth: pct > 0 ? 6 : 0,
          transition: 'width 0.6s cubic-bezier(0.34,1.56,0.64,1)',
        }} />
      </div>

      {/* Status pills */}
      <div style={{ display: 'flex', gap: 7, flexWrap: 'wrap' }}>
        {[
          { key: 'pending',   label: '等待',  color: theme.textMuted,  bg: theme.bgElevated },
          { key: 'running',   label: '执行中', color: theme.yellow,     bg: theme.warningBg },
          { key: 'completed', label: '完成',  color: theme.success,    bg: theme.successBg },
          { key: 'failed',    label: '失败',  color: theme.danger,     bg: theme.dangerBg },
        ].filter(s => counts[s.key] > 0).map(s => (
          <span key={s.key} style={{
            display: 'inline-flex', alignItems: 'center', gap: 5,
            padding: '3px 10px', borderRadius: 99,
            background: s.bg, border: `1px solid ${s.color}44`,
            fontSize: theme.fsSm, fontWeight: 700, color: s.color,
          }}>
            <span style={{
              width: 6, height: 6, borderRadius: '50%', background: s.color,
              animation: s.key === 'running' ? 'sgDotPulse 1.3s infinite' : 'none',
            }} />
            {counts[s.key]} {s.label}
          </span>
        ))}
      </div>
    </div>
  );
}

// ── Execution path breadcrumb ──────────────────────────────────────────────────
function LayerSparkline({ layer, taskStatuses }) {
  const total = layer.length;
  const done  = layer.filter(t => taskStatuses[t.id] === 'completed').length;
  const run   = layer.filter(t => taskStatuses[t.id] === 'running').length;
  const fail  = layer.filter(t => taskStatuses[t.id] === 'failed').length;
  const pct   = total ? Math.round((done / total) * 100) : 0;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
      <div style={{ width: 32, height: 4, background: theme.border, borderRadius: 99, overflow: 'hidden' }}>
        <div style={{ height: '100%', width: pct + '%', borderRadius: 99,
          background: fail > 0 ? SC.failed : run > 0 ? SC.running : done === total ? SC.done : theme.textMuted,
          transition: 'width 0.5s',
        }} />
      </div>
      <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>{pct}%</span>
    </div>
  );
}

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
        letterSpacing: '0.07em', textTransform: 'uppercase', flexShrink: 0,
        marginRight: 3,
      }}>执行路径</span>

      {layers.map((layer, i) => {
        const allDone  = layer.every(t => taskStatuses[t.id] === 'completed');
        const anyRun   = layer.some(t  => taskStatuses[t.id] === 'running');
        const anyFail  = layer.some(t  => taskStatuses[t.id] === 'failed');
        const c = anyFail ? SC.failed : allDone ? SC.done : anyRun ? SC.running : theme.textMuted;

        return (
          <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
            {i > 0 && (
              <svg width="22" height="10" style={{ flexShrink: 0 }}>
                <defs>
                  <marker id={`arc-${i}`} markerWidth="6" markerHeight="5"
                    refX="5" refY="2.5" orient="auto">
                    <polygon points="0 0, 6 2.5, 0 5" fill={c} />
                  </marker>
                </defs>
                <line x1="0" y1="5" x2="15" y2="5" stroke={c} strokeWidth="1.5"
                  markerEnd={`url(#arc-${i})`} />
              </svg>
            )}
            <div style={{
              padding: '3px 9px', borderRadius: 99, fontSize: theme.fsXs, fontWeight: 700,
              background: anyFail ? theme.dangerBg : allDone ? theme.successBg : anyRun ? theme.warningBg : theme.bgSurface,
              color: c, border: `1px solid ${c}44`,
              display: 'flex', alignItems: 'center', gap: 5,
              flexShrink: 0,
            }}>
              <span>{layer.length > 1
                ? `⫿ ${layer.length}×`
                : (layer[0]
                  ? (TYPE_META[layer[0].type] || TYPE_META.default).icon + ' '
                    + (layer[0].description?.split(' ').slice(0, 2).join(' ') || '')
                  : '⚙️')}</span>
              <LayerSparkline layer={layer} taskStatuses={taskStatuses} />
            </div>
          </div>
        );
      })}

      {/* Synthesizer */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
        <svg width="22" height="10"><line x1="0" y1="5" x2="22" y2="5" stroke={theme.accent}
          strokeWidth="1.5" strokeDasharray="4 2" /></svg>
        <div style={{
          padding: '3px 9px', borderRadius: 99, fontSize: theme.fsXs, fontWeight: 700,
          background: `${theme.accent}14`, color: theme.accent,
          border: `1px solid ${theme.accent}44`, flexShrink: 0,
        }}>🧩 汇总</div>
      </div>
    </div>
  );
}

// ── Result detail panel ────────────────────────────────────────────────────────
function ResultPanel({ taskId, tasks, taskStatuses, taskResults, onClose }) {
  const task   = tasks.find(t => t.id === taskId);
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
      animation: 'sgSlideDown 0.2s ease',
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8,
        padding: '10px 14px',
        background: `linear-gradient(135deg,${st.dot}0f,${st.dot}06)`,
        borderBottom: `1px solid ${st.dot}33`,
      }}>
        <span style={{ fontSize: theme.fsLg }}>{tm.icon}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary,
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            Task #{task.id} — {task.description}
          </div>
          <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 2,
            display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {task.depends_on?.length > 0 && (
              <span>依赖: {task.depends_on.map(d => `#${d}`).join(', ')}</span>
            )}
            {task.skill_hint && <span style={{ color: theme.violet }}>⚡ {task.skill_hint}</span>}
            {task.estimated_seconds > 0 && <span>预计 ~{task.estimated_seconds}s</span>}
          </div>
        </div>
        <span style={{
          fontSize: theme.fsSm, fontWeight: 700, padding: '3px 10px', borderRadius: 99,
          background: st.bg, color: st.color, border: `1px solid ${st.dot}55`,
          flexShrink: 0,
        }}>{st.label}</span>
        <button onClick={onClose} style={{
          background: 'none', border: 'none', cursor: 'pointer',
          color: theme.textMuted, fontSize: 20, lineHeight: 1, padding: '0 4px',
          flexShrink: 0,
        }}>×</button>
      </div>

      <div style={{ padding: '10px 14px' }}>
        {result ? (
          <pre style={{
            fontSize: theme.fsSm, color: theme.textSecondary, whiteSpace: 'pre-wrap',
            background: theme.bgElevated, borderRadius: 8, padding: '10px 12px',
            border: `1px solid ${theme.border}`,
            maxHeight: 220, overflowY: 'auto', margin: 0,
            fontFamily: theme.fontMono, lineHeight: 1.6,
          }}>
            {typeof result === 'string' ? result : JSON.stringify(result, null, 2)}
          </pre>
        ) : (
          <div style={{
            fontSize: theme.fsSm, color: theme.textMuted, fontStyle: 'italic', padding: '6px 0',
          }}>
            {status === 'pending'  ? '任务尚未开始…'
            : status === 'running'  ? '⏳ 正在执行中，请稍候…'
            : status === 'skipped' ? '此任务因依赖失败而被跳过。'
            : '暂无输出结果。'}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Role metadata (shared with chat bubbles via export) ───────────────────────
export const ROLE_META = {
  researcher: { icon: '🔍', color: '#0369a1', bg: 'rgba(3,105,161,0.08)',   border: 'rgba(3,105,161,0.28)',   label: '研究员' },
  coder:      { icon: '💻', color: '#0f766e', bg: 'rgba(15,118,110,0.08)',  border: 'rgba(15,118,110,0.28)',  label: '程序员' },
  writer:     { icon: '✍️', color: '#b45309', bg: 'rgba(180,83,9,0.08)',    border: 'rgba(180,83,9,0.28)',    label: '写作员' },
  analyst:    { icon: '📊', color: '#7c3aed', bg: 'rgba(124,58,237,0.08)',  border: 'rgba(124,58,237,0.28)',  label: '分析师' },
  default:    { icon: '⚙️', color: theme.textMuted, bg: theme.bgElevated, border: theme.borderStrong, label: 'Worker' },
};

// ── Workers sidebar (on-time mode only) ───────────────────────────────────────
function WorkersPanel({ workers }) {
  const entries = Object.entries(workers);
  if (!entries.length) return null;

  return (
    <div style={{
      width: 148, flexShrink: 0,
      borderRight: `1px solid ${theme.border}`,
      background: theme.bgSidebar,
      padding: '10px 8px', overflowY: 'auto',
    }}>
      <div style={{
        fontSize: theme.fsXs, fontWeight: 800, color: theme.textMuted,
        letterSpacing: '0.09em', textTransform: 'uppercase',
        padding: '0 4px 7px', borderBottom: `1px solid ${theme.border}`,
        marginBottom: 8,
      }}>🤖 实时工作者</div>

      {entries.map(([name, w]) => {
        const rm = ROLE_META[w.role] || ROLE_META.default;
        const isRunning = w.status === 'running';
        const isIdle    = !isRunning;

        return (
          <div key={name} style={{
            borderRadius: 9, marginBottom: 6, overflow: 'hidden',
            border: `1.5px solid ${isRunning ? rm.border : theme.border}`,
            background: isRunning
              ? `linear-gradient(135deg, ${rm.bg}, ${theme.bgSurface})`
              : theme.bgElevated,
            boxShadow: isRunning
              ? `0 0 0 3px ${rm.border}44, 0 2px 8px rgba(0,0,0,0.05)`
              : 'none',
            transition: 'all 0.3s',
          }}>
            {/* Role header */}
            <div style={{
              display: 'flex', alignItems: 'center', gap: 5,
              padding: '6px 8px 5px',
              borderBottom: `1px solid ${isRunning ? rm.border + '55' : theme.borderLight}`,
              background: isRunning ? rm.bg + 'cc' : 'transparent',
            }}>
              <span style={{ fontSize: theme.fsSm }}>{rm.icon}</span>
              <span style={{
                fontSize: theme.fsXs, fontWeight: 800, color: rm.color,
                letterSpacing: '-0.01em', flex: 1,
              }}>{rm.label}</span>
              <span style={{
                width: 7, height: 7, borderRadius: '50%',
                background: isRunning ? '#22c55e' : '#d1d5db',
                flexShrink: 0,
                boxShadow: isRunning ? '0 0 0 2px #22c55e33' : 'none',
                animation: isRunning ? 'sgDotPulse 1.3s ease-in-out infinite' : 'none',
              }} />
            </div>

            {/* Worker name + task */}
            <div style={{ padding: '5px 8px 6px' }}>
              <div style={{
                fontSize: theme.fsXs, color: theme.textMuted, fontFamily: 'monospace',
                overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                marginBottom: isRunning && w.taskId ? 3 : 0,
              }}>{name}</div>

              {isRunning && w.taskId && (
                <div style={{
                  fontSize: theme.fsXs, color: rm.color, fontWeight: 600,
                  overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                  display: 'flex', alignItems: 'center', gap: 3,
                }}>
                  <span style={{
                    display: 'inline-block',
                    animation: 'sgDotPulse 1.3s infinite',
                  }}>▶</span>
                  #{w.taskId}
                  {w.desc && (
                    <span style={{
                      color: '#94a3b8', fontWeight: 400,
                      overflow: 'hidden', textOverflow: 'ellipsis',
                    }}>&nbsp;{w.desc.slice(0, 18)}{w.desc.length > 18 ? '…' : ''}</span>
                  )}
                </div>
              )}
              {isIdle && (
                <div style={{ fontSize: theme.fsXs, color: theme.textMuted }}>空闲</div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ── Main export ────────────────────────────────────────────────────────────────
export function SwarmGraph({ tasks = [], taskStatuses = {}, taskResults = {}, workers = {}, onNodeClick }) {
  const [selectedId, setSelectedId]   = useState(null);
  const [expanded,   setExpanded]     = useState(false);
  const nodeRefs    = useRef({});
  const wrapperRef  = useRef(null);
  const getElapsed  = useElapsedTimers(taskStatuses);

  const { layers } = useMemo(() => computeLayers(tasks), [tasks]);

  // Auto-expand when there are many layers so users see all agents
  const autoExpandThreshold = ROWS_PER_VIEWPORT + 1;

  useEffect(() => {
    if (layers.length >= autoExpandThreshold) setExpanded(true);
  }, [layers.length, autoExpandThreshold]);

  useEffect(() => {
    if (selectedId && !tasks.find(t => t.id === selectedId)) setSelectedId(null);
  }, [tasks, selectedId]);

  const handleSelect = useCallback((id) => {
    const next = selectedId === id ? null : id;
    setSelectedId(next);
    if (next && onNodeClick) {
      const task = tasks.find(t => t.id === id);
      onNodeClick(task, taskStatuses[id], taskResults[id]);
    }
  }, [selectedId, tasks, taskStatuses, taskResults, onNodeClick]);

  if (tasks.length === 0) return null;

  // Canvas height: collapsed = fits ~4 rows, expanded = shows everything
  const layerH = NODE_H + H_GAP;
  const fullH  = layers.length * layerH + layerH + PAD_Y * 2; // +1 for synthesizer row
  const collapsedH = Math.min(fullH, ROWS_PER_VIEWPORT * layerH + PAD_Y * 2);
  const canvasH = expanded ? fullH + 40 : collapsedH;
  const hasWorkers = Object.keys(workers).length > 0;

  return (
    <div style={{
      background: theme.bgMsgAI, border: `1.5px solid ${theme.border}`,
      borderRadius: 16, overflow: 'hidden',
      fontFamily: theme.fontSans,
      boxShadow: '0 4px 28px rgba(0,0,0,0.08)',
      width: '100%',
    }}>
      <style>{`
        @keyframes sgRing {
          0%   { transform: scale(1);    opacity: 0.6; }
          100% { transform: scale(1.22); opacity: 0; }
        }
        @keyframes sgDotPulse {
          0%,100% { opacity: 1; }
          50%     { opacity: 0.45; }
        }
        @keyframes sgSlideDown {
          from { opacity: 0; transform: translateY(-6px); }
          to   { opacity: 1; transform: translateY(0); }
        }
      `}</style>

      <style>{`
        @keyframes sgProgressPulse {
          0%,100% { width: 55%; opacity: 1; }
          50%     { width: 75%; opacity: 0.8; }
        }
      `}</style>

      {/* Dark header with stats */}
      <StatsHeader tasks={tasks} taskStatuses={taskStatuses} layers={layers} />

      {/* Execution path breadcrumb */}
      <ExecPath layers={layers} taskStatuses={taskStatuses} />

      {/* Body: Workers sidebar (left) + Graph canvas (right) */}
      <div style={{ display: 'flex', alignItems: 'stretch' }}>

        {/* Left: active workers panel — only shown when on-time workers are visible */}
        {hasWorkers && <WorkersPanel workers={workers} />}

        {/* Graph canvas — height is dynamic; collapses/expands via toggle */}
        <div
          ref={wrapperRef}
          style={{
            flex: 1, overflowX: 'auto', overflowY: 'auto',
            padding: `${PAD_Y}px ${PAD_X}px`,
            background: theme.bg,
            position: 'relative', minHeight: MIN_CANVAS_H,
            height: canvasH,
            transition: 'height 0.35s cubic-bezier(0.4,0,0.2,1)',
            // Responsive: never force-shrink nodes; let container scroll instead
            boxSizing: 'border-box',
          }}
        >
        {/* SVG edge overlay */}
        <EdgeOverlay
          layers={layers}
          taskStatuses={taskStatuses}
          nodeRefs={nodeRefs}
          wrapperRef={wrapperRef}
        />

        {/* Layer rows — vertical layout, top→bottom */}
        <div style={{
          display: 'flex', flexDirection: 'column', gap: H_GAP, alignItems: 'flex-start',
          position: 'relative', zIndex: 2,
          minWidth: 'max-content',  // prevents rows from wrapping/squishing
        }}>
          {layers.map((layer, i) => {
            const allDone  = layer.every(t => taskStatuses[t.id] === 'completed');
            const anyRun   = layer.some(t  => taskStatuses[t.id] === 'running');
            const colColor = anyRun ? theme.yellow : allDone ? theme.success : theme.textMuted;

            return (
              <div key={i} style={{
                display: 'flex', flexDirection: 'row', alignItems: 'center',
                gap: V_GAP,
              }}>
                {/* Row label */}
                <div style={{
                  marginRight: 6, display: 'flex',
                  flexDirection: 'column', alignItems: 'center', gap: 4,
                  minWidth: 44,
                }}>
                  <div style={{
                    fontSize: theme.fsXs, fontWeight: 800, letterSpacing: '0.08em',
                    textTransform: 'uppercase', color: colColor, textAlign: 'center',
                  }}>
                    {i === 0 ? '起点' : `第 ${i + 1} 层`}
                  </div>
                  {layer.length > 1 && (
                    <div style={{
                      fontSize: theme.fsXs, padding: '2px 6px', borderRadius: 99,
                      fontWeight: 700, color: colColor,
                      background: anyRun ? theme.warningBg : allDone ? theme.successBg : theme.bgElevated,
                      border: `1px solid ${colColor}44`,
                      textAlign: 'center',
                    }}>
                      ⫿ {layer.length}
                    </div>
                  )}
                </div>

                {/* Node cards in a row */}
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

          {/* Synthesizer endpoint — centered row at the bottom */}
          <div style={{
            display: 'flex', flexDirection: 'row', alignItems: 'center',
            justifyContent: 'center', gap: 10,
          }}>
            <div style={{
              fontSize: theme.fsXs, fontWeight: 800,
              letterSpacing: '0.08em', textTransform: 'uppercase', color: theme.textMuted,
              minWidth: 44, textAlign: 'right',
            }}>输出</div>
            <div style={{
              width: 72, height: NODE_H, borderRadius: 12,
              background: `linear-gradient(135deg,${theme.accent}16,${theme.accent}06)`,
              border: `1.8px dashed ${theme.accent}66`,
              display: 'flex', flexDirection: 'column',
              alignItems: 'center', justifyContent: 'center', gap: 5,
            }}>
              <span style={{ fontSize: 20 }}>🧩</span>
              <span style={{
                fontSize: theme.fsXs, fontWeight: 700, color: theme.accent,
                letterSpacing: '0.04em',
              }}>汇总</span>
            </div>
          </div>
        </div>
        </div>{/* end canvas */}
      </div>{/* end body flex */}

      {/* Click-to-expand result panel */}
      {selectedId && (
        <ResultPanel
          taskId={selectedId}
          tasks={tasks}
          taskStatuses={taskStatuses}
          taskResults={taskResults}
          onClose={() => setSelectedId(null)}
        />
      )}

      {/* Expand / collapse toggle — shown when content is taller than collapsed view */}
      {fullH > collapsedH && (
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
              : <><span style={{ fontSize: theme.fsXs }}>▼</span> 展开所有 {tasks.length} 个 Agent</>}
          </button>
        </div>
      )}
    </div>
  );
}

// ── Backward-compat export ─────────────────────────────────────────────────────
export function SwarmNodeDetail({ task, status, result, onClose }) {
  if (!task) return null;
  const st = STATUS_META[status] || STATUS_META.pending;
  const tm = TYPE_META[task.type] || TYPE_META.default;
  return (
    <div style={{
      background: theme.bgMsgAI, border: `1.5px solid ${st.dot}55`,
      borderRadius: 12, padding: '12px 14px',
      fontFamily: theme.fontSans,
      boxShadow: '0 4px 16px rgba(0,0,0,0.08)', marginTop: 6,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        <span>{tm.icon}</span>
        <span style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary, flex: 1 }}>
          Task #{task.id}: {task.description}
        </span>
        <span style={{ fontSize: theme.fsSm, padding: '2px 8px', borderRadius: 10,
          background: st.bg, color: st.color, border: `1px solid ${st.dot}44` }}>
          {st.label}
        </span>
        <button onClick={onClose} style={{
          border: 'none', background: 'none', cursor: 'pointer',
          color: theme.textMuted, fontSize: theme.fsLg, padding: 2 }}>×</button>
      </div>
      {result && (
        <pre style={{
          fontSize: theme.fsSm, color: theme.textMuted, whiteSpace: 'pre-wrap',
          background: theme.bgElevated, borderRadius: 8, padding: '8px 10px',
          border: `1px solid ${theme.border}`, maxHeight: 200, overflowY: 'auto',
          margin: 0, fontFamily: theme.fontMono,
        }}>{result}</pre>
      )}
    </div>
  );
}
