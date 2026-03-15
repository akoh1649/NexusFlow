/**
 * ToolsPanel — Slide-in drawer showing all tools available to Agent workers.
 *
 * Groups:
 *  🔧 Built-in     — core worker_tools functions (file I/O, web, code exec, etc.)
 *  🌐 MCP          — tools from enabled MCP servers
 *  ⚡ Skills        — available skill workflows
 *  📦 Toolset       — user-accumulated code tools (auto-saved from past tasks)
 *
 * Data: GET /api/tools/list
 */

import { useCallback, useEffect, useState } from 'react';
import { theme } from '../theme';

// ── Category colours ──────────────────────────────────────────────────────────
const SOURCE_META = {
  built_in: { icon: '🔧', label: '内置工具', color: theme.accent,    bg: `${theme.accent}10` },
  mcp:      { icon: '🌐', label: 'MCP 工具', color: '#0369a1',       bg: 'rgba(3,105,161,0.07)' },
  skill:    { icon: '⚡', label: 'Skills',   color: '#b05d0f',       bg: 'rgba(176,93,15,0.07)' },
  toolset:  { icon: '📦', label: '工具库',   color: '#1a7d5c',       bg: 'rgba(26,125,92,0.07)' },
};

// ── ToolCard ──────────────────────────────────────────────────────────────────
function ToolCard({ tool }) {
  const [expanded, setExpanded] = useState(false);
  const meta = SOURCE_META[tool.source] || SOURCE_META.built_in;

  const hasDetails = tool.full_doc || (tool.params && tool.params.length > 0) || tool.tags?.length > 0;

  return (
    <div style={{
      borderRadius: 10,
      border: `1px solid ${theme.border}`,
      background: expanded ? meta.bg : theme.bgSurface,
      marginBottom: 6,
      overflow: 'hidden',
      transition: 'all 0.15s ease',
    }}>
      {/* Header row */}
      <button
        onClick={() => hasDetails && setExpanded(x => !x)}
        style={{
          width: '100%', padding: '9px 12px',
          background: 'transparent', border: 'none',
          cursor: hasDetails ? 'pointer' : 'default',
          display: 'flex', alignItems: 'flex-start', gap: 9,
          textAlign: 'left', fontFamily: 'inherit',
        }}
      >
        {/* Source badge */}
        <span style={{
          fontSize: theme.fsMd, flexShrink: 0, marginTop: 1,
          filter: 'drop-shadow(0 1px 1px rgba(0,0,0,0.1))',
        }}>{meta.icon}</span>

        <div style={{ flex: 1, minWidth: 0 }}>
          {/* Tool name */}
          <div style={{
            fontSize: theme.fsSm, fontWeight: 700,
            color: theme.textPrimary,
            fontFamily: "'Cascadia Code', Consolas, monospace",
            whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
          }}>
            {tool.name}
          </div>
          {/* Description */}
          {tool.description && (
            <div style={{
              fontSize: theme.fsSm, color: theme.textSecondary, marginTop: 2,
              lineHeight: 1.5,
              whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
            }}>
              {tool.description}
            </div>
          )}
        </div>

        {/* Toolset quality badge */}
        {tool.quality !== undefined && (
          <span style={{
            fontSize: theme.fsXs, padding: '2px 6px', borderRadius: 99, flexShrink: 0,
            background: tool.quality >= 0.7 ? theme.successBg : theme.bgElevated,
            color: tool.quality >= 0.7 ? theme.success : theme.textMuted,
            border: `1px solid ${tool.quality >= 0.7 ? '#bbf7d0' : theme.border}`,
            fontWeight: 600,
          }}>
            {Math.round(tool.quality * 100)}%
          </span>
        )}

        {/* Expand chevron */}
        {hasDetails && (
          <span style={{
            fontSize: theme.fsXs, color: theme.textMuted, flexShrink: 0, marginTop: 2,
            transition: 'transform 0.15s',
            transform: expanded ? 'rotate(180deg)' : 'rotate(0)',
          }}>▾</span>
        )}
      </button>

      {/* Expanded detail */}
      {expanded && hasDetails && (
        <div style={{
          padding: '0 12px 12px',
          borderTop: `1px solid ${theme.border}`,
          marginTop: 2,
        }}>
          {/* Full docstring */}
          {tool.full_doc && (
            <pre style={{
              fontSize: theme.fsXs, color: theme.textSecondary,
              background: theme.bgSurface, borderRadius: 7,
              padding: '8px 10px', marginTop: 8,
              whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              fontFamily: 'inherit', lineHeight: 1.6,
              maxHeight: 200, overflowY: 'auto',
            }}>{tool.full_doc}</pre>
          )}

          {/* Parameters */}
          {tool.params && tool.params.length > 0 && (
            <div style={{ marginTop: 8 }}>
              <div style={{ fontSize: theme.fsXs, fontWeight: 700, color: theme.textMuted, letterSpacing: '0.08em', textTransform: 'uppercase', marginBottom: 5 }}>
                参数
              </div>
              {tool.params.map(p => (
                <div key={p.name} style={{
                  display: 'flex', alignItems: 'center', gap: 6,
                  marginBottom: 3, flexWrap: 'wrap',
                }}>
                  <code style={{
                    fontSize: theme.fsSm, fontWeight: 600,
                    color: meta.color,
                    background: meta.bg, borderRadius: 4,
                    padding: '1px 6px',
                  }}>{p.name}</code>
                  {p.type && (
                    <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>{p.type}</span>
                  )}
                  {!p.required && p.default !== undefined && (
                    <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>
                      = {p.default}
                    </span>
                  )}
                  {p.required && (
                    <span style={{
                      fontSize: theme.fsXs, color: theme.danger, fontWeight: 700,
                      background: theme.dangerBg, padding: '1px 4px', borderRadius: 4,
                    }}>必填</span>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* Toolset tags + stats */}
          {tool.tags && tool.tags.length > 0 && (
            <div style={{ marginTop: 8, display: 'flex', gap: 4, flexWrap: 'wrap' }}>
              {tool.tags.map(t => (
                <span key={t} style={{
                  fontSize: theme.fsXs, padding: '2px 6px', borderRadius: 99,
                  background: theme.bgSurface, color: theme.textMuted,
                  border: `1px solid ${theme.border}`,
                }}>{t}</span>
              ))}
            </div>
          )}
          {tool.use_count > 0 && (
            <div style={{ marginTop: 5, fontSize: theme.fsXs, color: theme.textMuted }}>
              已使用 {tool.use_count} 次 · {tool.language}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ── ToolGroup ─────────────────────────────────────────────────────────────────
function ToolGroup({ source, tools }) {
  const [open, setOpen] = useState(true);
  const meta = SOURCE_META[source] || SOURCE_META.built_in;

  if (!tools || tools.length === 0) return null;

  return (
    <div style={{ marginBottom: 10 }}>
      {/* Group header */}
      <button
        onClick={() => setOpen(o => !o)}
        style={{
          width: '100%', padding: '7px 10px',
          background: meta.bg,
          border: `1px solid ${meta.color}30`,
          borderRadius: 9, cursor: 'pointer',
          display: 'flex', alignItems: 'center', gap: 8,
          marginBottom: open ? 6 : 0,
          fontFamily: 'inherit',
          transition: 'all 0.13s',
        }}
      >
        <span style={{ fontSize: theme.fsLg }}>{meta.icon}</span>
        <span style={{ flex: 1, fontSize: theme.fsSm, fontWeight: 700, color: meta.color, textAlign: 'left' }}>
          {meta.label}
        </span>
        <span style={{
          fontSize: theme.fsXs, padding: '2px 7px', borderRadius: 99,
          background: meta.color + '20', color: meta.color,
          fontWeight: 700, flexShrink: 0,
        }}>{tools.length}</span>
        <span style={{ fontSize: theme.fsXs, color: meta.color, transition: 'transform 0.15s',
                       transform: open ? 'rotate(180deg)' : 'rotate(0)' }}>▾</span>
      </button>

      {open && (
        <div style={{ paddingLeft: 2 }}>
          {tools.map((t, i) => <ToolCard key={t.id || t.name + i} tool={t} />)}
        </div>
      )}
    </div>
  );
}

// ── Main ToolsPanel ───────────────────────────────────────────────────────────
export function ToolsPanel({ open, onClose }) {
  const [data,    setData]    = useState(null);
  const [loading, setLoading] = useState(false);
  const [error,   setError]   = useState(null);
  const [search,  setSearch]  = useState('');

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res  = await fetch('/api/tools/list');
      const json = await res.json();
      setData(json);
    } catch (e) {
      setError('无法加载工具列表：' + e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { if (open) refresh(); }, [open, refresh]);

  if (!open) return null;

  // Filter across all groups
  const q = search.toLowerCase().trim();
  function filterTools(arr) {
    if (!q) return arr || [];
    return (arr || []).filter(t =>
      t.name.toLowerCase().includes(q) ||
      (t.description || '').toLowerCase().includes(q) ||
      (t.tags || []).some(tag => tag.includes(q))
    );
  }

  const filtered = data ? {
    built_in: filterTools(data.built_in),
    mcp:      filterTools(data.mcp),
    skill:    filterTools(data.skills),
    toolset:  filterTools(data.toolset),
  } : {};

  const totalFiltered = Object.values(filtered).reduce((s, a) => s + a.length, 0);
  const totalAll = data?.counts?.total ?? 0;

  return (
    <>
      {/* Backdrop */}
      <div
        onClick={onClose}
        style={{
          position: 'fixed', inset: 0, zIndex: 200,
          background: 'rgba(0,0,0,0.22)',
          backdropFilter: 'blur(3px)',
          animation: 'fadeIn 0.15s ease',
        }}
      />

      {/* Drawer */}
      <div style={{
        position: 'fixed', top: 0, right: 0, bottom: 0,
        width: 420, zIndex: 201,
        background: theme.bg,
        borderLeft: `1px solid ${theme.border}`,
        display: 'flex', flexDirection: 'column',
        boxShadow: '-8px 0 32px rgba(0,0,0,0.12)',
        animation: 'slideUp 0.18s ease',
      }}>

        {/* Header */}
        <div style={{
          padding: '16px 18px 14px',
          borderBottom: `1px solid ${theme.border}`,
          background: `linear-gradient(135deg, ${theme.bgSurface}, ${theme.bg})`,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
            <div style={{
              width: 36, height: 36, borderRadius: 10,
              background: `linear-gradient(135deg, ${theme.accent}, ${theme.accent})`,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: theme.fsXl, boxShadow: `0 3px 10px ${theme.accent}40`,
            }}>🔧</div>
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary }}>
                Agent 工具库
              </div>
              <div style={{ fontSize: theme.fsXs, color: theme.textMuted }}>
                {loading ? '加载中…' : `${totalAll} 个工具可用 · Agent 模式`}
              </div>
            </div>
            <button
              onClick={refresh}
              title="刷新"
              style={{
                width: 32, height: 32, borderRadius: 8,
                border: `1px solid ${theme.border}`,
                background: theme.bgSurface, cursor: 'pointer',
                fontSize: theme.fsMd, color: theme.textMuted,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                transition: 'all 0.13s',
              }}
              onMouseEnter={e => { e.currentTarget.style.borderColor = theme.accent; e.currentTarget.style.color = theme.accent; }}
              onMouseLeave={e => { e.currentTarget.style.borderColor = theme.border; e.currentTarget.style.color = theme.textMuted; }}
            >↻</button>
            <button
              onClick={onClose}
              style={{
                width: 32, height: 32, borderRadius: 8,
                border: 'none', background: 'transparent',
                cursor: 'pointer', fontSize: theme.fsXl, color: theme.textMuted,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
              }}
            >✕</button>
          </div>

          {/* Stats pills */}
          {data && (
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {Object.entries(SOURCE_META).map(([k, m]) => {
                const count = k === 'skill' ? (data.counts?.skills ?? 0) : (data.counts?.[k] ?? 0);
                if (count === 0) return null;
                return (
                  <span key={k} style={{
                    fontSize: theme.fsXs, padding: '3px 9px', borderRadius: 99,
                    background: m.bg, color: m.color,
                    border: `1px solid ${m.color}30`,
                    fontWeight: 600,
                  }}>
                    {m.icon} {m.label} {count}
                  </span>
                );
              })}
            </div>
          )}
        </div>

        {/* Search */}
        <div style={{ padding: '10px 14px 6px' }}>
          <div style={{ position: 'relative' }}>
            <span style={{
              position: 'absolute', left: 11, top: '50%', transform: 'translateY(-50%)',
              fontSize: theme.fsMd, color: theme.textMuted, pointerEvents: 'none',
            }}>🔍</span>
            <input
              placeholder="搜索工具名称、功能描述…"
              value={search}
              onChange={e => setSearch(e.target.value)}
              style={{
                width: '100%', padding: '8px 12px 8px 32px',
                borderRadius: 9, border: `1.5px solid ${theme.border}`,
                background: theme.bgSurface, color: theme.textPrimary,
                fontSize: theme.fsSm, fontFamily: 'inherit', outline: 'none',
                boxSizing: 'border-box',
                transition: 'border-color 0.15s',
              }}
              onFocus={e => e.target.style.borderColor = theme.accent}
              onBlur={e  => e.target.style.borderColor = theme.border}
            />
            {search && (
              <button
                onClick={() => setSearch('')}
                style={{
                  position: 'absolute', right: 8, top: '50%', transform: 'translateY(-50%)',
                  background: 'none', border: 'none', cursor: 'pointer',
                  fontSize: theme.fsMd, color: theme.textMuted, lineHeight: 1,
                }}
              >×</button>
            )}
          </div>
          {search && (
            <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 4, paddingLeft: 2 }}>
              找到 {totalFiltered} 个匹配工具
            </div>
          )}
        </div>

        {/* Content */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '4px 12px 20px' }}>
          {loading && (
            <div style={{
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              gap: 10, padding: '60px 0', color: theme.textMuted, fontSize: theme.fsMd,
            }}>
              <div style={{
                width: 20, height: 20, borderRadius: '50%',
                border: `2px solid ${theme.border}`,
                borderTopColor: theme.accent,
                animation: 'spin 0.8s linear infinite',
              }} />
              加载工具列表…
            </div>
          )}

          {error && (
            <div style={{
              padding: 16, borderRadius: 10,
              background: theme.dangerBg, border: `1px solid ${theme.dangerBorder}`,
              color: theme.danger, fontSize: theme.fsSm, margin: '10px 0',
            }}>{error}</div>
          )}

          {!loading && !error && data && (
            <>
              <ToolGroup source="built_in" tools={filtered.built_in} />
              <ToolGroup source="mcp"      tools={filtered.mcp}      />
              <ToolGroup source="skill"    tools={filtered.skill}     />
              <ToolGroup source="toolset"  tools={filtered.toolset}   />

              {q && totalFiltered === 0 && (
                <div style={{
                  textAlign: 'center', padding: '40px 20px',
                  color: theme.textMuted, fontSize: theme.fsMd,
                }}>
                  <div style={{ fontSize: 32, marginBottom: 10 }}>🔍</div>
                  没有匹配 "{search}" 的工具
                </div>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        <div style={{
          padding: '10px 16px',
          borderTop: `1px solid ${theme.border}`,
          background: theme.bgSurface,
          fontSize: theme.fsXs, color: theme.textMuted, lineHeight: 1.8,
        }}>
          <div>🔧 内置工具 · 🌐 MCP · ⚡ Skills · 📦 用户工具库</div>
          <div>成功执行的代码文件将自动保存到工具库 📦</div>
        </div>
      </div>

      <style>{`
        @keyframes spin { to { transform: rotate(360deg); } }
        @keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }
        @keyframes slideUp { from { transform: translateX(30px); opacity: 0; } to { transform: translateX(0); opacity: 1; } }
      `}</style>
    </>
  );
}
