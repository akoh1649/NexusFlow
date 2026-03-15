/**
 * SearchSettings — Centralized search engine configuration panel.
 *
 * Provides a single source of truth for ALL search integrations used
 * by Skills, MCPs, and Agent tools. Each skill/MCP reads the active
 * engine config from this store before falling back to its own settings.
 *
 * Supported engines:
 *   • DuckDuckGo (built-in, no key required — fallback when all else fails)
 *   • SerpAPI (Google via serper.dev or serpapi.com)
 *   • Tavily (AI-optimized search, tavily.com)
 *   • Bing Search (Azure Cognitive Services)
 *   • Brave Search (brave.com/search/api)
 *   • Searx (self-hosted, no key)
 *   • Google Custom Search (CSE)
 *
 * The backend persists config to search_config.json and exposes
 * GET/PUT /api/settings/search.
 */
import { useState, useEffect } from 'react';
import { theme } from '../../theme';

const API = '/api/settings/search';

const ENGINES = [
  {
    id: 'bing_cn',
    name: 'Bing China',
    icon: '🔷',
    desc: '✅ No API Key required. Accessible globally via cn.bing.com. Reliable quality for both Chinese and English queries. Recommended free engine.',
    color: '#0078d4',
    keyRequired: false,
    fields: [],
    docs: 'https://cn.bing.com',
    chinaOk: true,
  },
  {
    id: 'baidu',
    name: 'Baidu Search',
    icon: '🔴',
    desc: '✅ No API Key required. Largest Chinese-language search engine. Best coverage for Chinese-language content.',
    color: '#2932e1',
    keyRequired: false,
    fields: [],
    docs: 'https://www.baidu.com',
    chinaOk: true,
  },
  {
    id: 'duckduckgo',
    name: 'DuckDuckGo',
    icon: '🦆',
    desc: '⚠️ Blocked in mainland China. No API Key required. Good for lightweight tasks outside China; has rate limits.',
    color: '#de5833',
    keyRequired: false,
    fields: [],
    docs: 'https://duckduckgo.com',
    chinaOk: false,
  },
  {
    id: 'tavily',
    name: 'Tavily AI Search',
    icon: '🔮',
    desc: '✅ Globally accessible. AI-optimised search API returning structured summaries. Recommended paid engine for highest accuracy.',
    color: '#6366f1',
    keyRequired: true,
    fields: [{ key: 'api_key', label: 'API Key', placeholder: 'tvly-...', type: 'password' }],
    docs: 'https://tavily.com',
    chinaOk: true,
  },
  {
    id: 'bing',
    name: 'Bing Search (Azure)',
    icon: '🅱',
    desc: '✅ Globally accessible via Azure. Enterprise-grade Microsoft Bing search. Requires Azure subscription.',
    color: '#0078d4',
    keyRequired: true,
    fields: [
      { key: 'api_key',      label: 'Subscription Key', placeholder: 'Azure key...', type: 'password' },
      { key: 'endpoint',     label: 'Endpoint',          placeholder: 'https://api.bing.microsoft.com', type: 'text' },
    ],
    docs: 'https://docs.microsoft.com/azure/cognitive-services/bing-web-search',
    chinaOk: true,
  },
  {
    id: 'serpapi',
    name: 'SerpAPI (Google)',
    icon: '🔍',
    desc: '⚠️ Blocked in mainland China (Google-dependent). Highest quality results outside China. Pay-per-use.',
    color: '#4285f4',
    keyRequired: true,
    fields: [{ key: 'api_key', label: 'API Key', placeholder: 'your-serpapi-key', type: 'password' }],
    docs: 'https://serpapi.com',
    chinaOk: false,
  },
  {
    id: 'brave',
    name: 'Brave Search',
    icon: '🦁',
    desc: '⚠️ Unreliable in mainland China. Independent index, privacy-friendly. 2 000 free queries/month. Best used outside China.',
    color: '#fb542b',
    keyRequired: true,
    fields: [{ key: 'api_key', label: 'API Key', placeholder: 'BSA...', type: 'password' }],
    docs: 'https://brave.com/search/api',
    chinaOk: false,
  },
  {
    id: 'google_cse',
    name: 'Google Custom Search',
    icon: '🌐',
    desc: '⚠️ Blocked in mainland China (Google-dependent). Use your Custom Search Engine ID outside China.',
    color: '#34a853',
    keyRequired: true,
    fields: [
      { key: 'api_key', label: 'API Key', placeholder: 'AIza...', type: 'password' },
      { key: 'cx',      label: 'Search Engine ID (cx)', placeholder: '017576662512468239146:...', type: 'text' },
    ],
    docs: 'https://developers.google.com/custom-search',
    chinaOk: false,
  },
  {
    id: 'searx',
    name: 'SearXNG (self-hosted)',
    icon: '🔒',
    desc: 'Open-source self-hosted meta-search engine. Fully private. Requires your own instance. Accessibility depends on deployment location.',
    color: '#3584e4',
    keyRequired: false,
    fields: [
      { key: 'base_url', label: 'Instance URL', placeholder: 'https://your-searx.example.com', type: 'text' },
    ],
    docs: 'https://searxng.org',
    chinaOk: null,
  },
];

const DEFAULT_CFG = {
  active_engine: 'bing_cn',
  fallback_enabled: true,
  fallback_chain: ['bing_cn', 'baidu'],
  max_results: 8,
  timeout_s: 12,
  engines: {},
};

function EngineCard({ engine, isActive, isConfigured, config, onSelect, onFieldChange }) {
  const [expanded, setExpanded] = useState(false);
  const hasFields = engine.fields.length > 0;

  return (
    <div style={{
      border: `1.5px solid ${isActive ? engine.color + 'aa' : theme.border}`,
      borderRadius: 11,
      background: isActive ? `linear-gradient(135deg, ${engine.color}0c, ${theme.bgSurface})` : theme.bgSurface,
      boxShadow: isActive ? `0 0 0 3px ${engine.color}18, ${theme.shadowMd}` : theme.shadow,
      transition: theme.transition,
      overflow: 'hidden',
    }}>
      {/* Card header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '12px 14px', cursor: 'pointer' }}
        onClick={() => hasFields && setExpanded(e => !e)}>
        <span style={{ fontSize: 20, flexShrink: 0 }}>{engine.icon}</span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: theme.fsMd, fontWeight: 600, color: theme.textPrimary }}>{engine.name}</span>
            {!engine.keyRequired && (
              <span style={{ fontSize: theme.fsXs, padding: '1px 7px', borderRadius: 99,
                background: theme.successBg, color: theme.success, border: `1px solid ${theme.successBorder}` }}>
                Free
              </span>
            )}
            {isConfigured && (
              <span style={{ fontSize: theme.fsXs, padding: '1px 7px', borderRadius: 99,
                background: `${engine.color}18`, color: engine.color, border: `1px solid ${engine.color}44` }}>
                ✓ Configured
              </span>
            )}
          </div>
          <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 2, lineHeight: 1.45 }}>
            {engine.desc}
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          {hasFields && (
            <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>{expanded ? '▲' : '▼'}</span>
          )}
          <button
            onClick={e => { e.stopPropagation(); onSelect(engine.id); }}
            style={{
              padding: '5px 14px', borderRadius: 99, border: 'none', cursor: 'pointer',
              fontSize: theme.fsSm, fontWeight: 600, fontFamily: 'inherit',
              background: isActive ? engine.color : theme.bgElevated,
              color: isActive ? '#fff' : theme.textSecondary,
              transition: theme.transition,
              boxShadow: isActive ? `0 2px 8px ${engine.color}44` : 'none',
            }}
          >
            {isActive ? '✓ Selected' : 'Use this engine'}
          </button>
        </div>
      </div>

      {/* Expandable config fields */}
      {expanded && hasFields && (
        <div style={{
          padding: '0 14px 14px',
          borderTop: `1px solid ${theme.borderLight}`,
          marginTop: 0, paddingTop: 12,
          display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 10,
        }}>
          {engine.fields.map(f => (
            <div key={f.key}>
              <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, marginBottom: 4, fontWeight: 500 }}>
                {f.label}
              </div>
              <input
                type={f.type}
                value={config?.[f.key] || ''}
                onChange={e => onFieldChange(engine.id, f.key, e.target.value)}
                placeholder={f.placeholder}
                style={{
                  width: '100%', background: theme.bgInput,
                  border: `1px solid ${theme.border}`, borderRadius: 7,
                  padding: '7px 10px', color: theme.textPrimary,
                  fontSize: theme.fsMd, outline: 'none',
                  boxSizing: 'border-box', fontFamily: 'inherit',
                  transition: 'border-color 0.14s',
                }}
                onFocus={e => { e.target.style.borderColor = engine.color; e.target.style.boxShadow = `0 0 0 2px ${engine.color}22`; }}
                onBlur={e  => { e.target.style.borderColor = theme.border; e.target.style.boxShadow = 'none'; }}
              />
            </div>
          ))}
          <div style={{ gridColumn: '1 / -1' }}>
            <a href={engine.docs} target="_blank" rel="noopener noreferrer"
              style={{ fontSize: theme.fsSm, color: theme.textAccent }}>
              📖 Docs →
            </a>
          </div>
        </div>
      )}
    </div>
  );
}

export default function SearchSettings() {
  const [cfg, setCfg]       = useState(DEFAULT_CFG);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving]   = useState(false);
  const [saved,  setSaved]    = useState(false);
  const [testResults, setTestResults] = useState({});
  const [testing, setTesting]         = useState(null);

  useEffect(() => {
    fetch(API).then(r => r.json()).then(d => { setCfg({ ...DEFAULT_CFG, ...d }); }).catch(() => {}).finally(() => setLoading(false));
  }, []);

  const save = async () => {
    setSaving(true);
    try {
      await fetch(API, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cfg) });
      setSaved(true); setTimeout(() => setSaved(false), 2500);
    } catch (e) { alert('Save failed: ' + e.message); }
    setSaving(false);
  };

  const testEngine = async (engineId) => {
    setTesting(engineId);
    try {
      const r = await fetch(`/api/settings/search/test/${engineId}`, { method: 'POST' });
      const d = await r.json();
      setTestResults(p => ({ ...p, [engineId]: d }));
    } catch (e) { setTestResults(p => ({ ...p, [engineId]: { ok: false, error: String(e) } })); }
    setTesting(null);
  };

  const setField = (engineId, fieldKey, value) => {
    setCfg(c => ({ ...c, engines: { ...c.engines, [engineId]: { ...(c.engines[engineId] || {}), [fieldKey]: value } } }));
  };

  const isConfigured = (engine) => {
    if (!engine.keyRequired) return true;
    const ec = cfg.engines[engine.id] || {};
    return engine.fields.some(f => ec[f.key] && ec[f.key].length > 0);
  };

  if (loading) return <div style={{ color: theme.textMuted, padding: 32, textAlign: 'center' }}>Loading search config…</div>;

  return (
    <div>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
        <div>
          <h3 style={{ fontSize: theme.fsXl, fontWeight: 700, color: theme.textPrimary, margin: 0 }}>Search Engine Config</h3>
          <p style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 3 }}>
            Configure the search engine used by all Skills, MCP tools, and Agent built-in search.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {saved && <span style={{ fontSize: theme.fsSm, color: theme.success, fontWeight: 600 }}>✓ Saved</span>}
          <button onClick={save} disabled={saving} style={{
            background: saving ? theme.border : `linear-gradient(135deg,${theme.accent},#6878d8)`,
            border: 'none', borderRadius: 8, padding: '7px 18px',
            color: '#fff', cursor: saving ? 'default' : 'pointer',
            fontSize: theme.fsMd, fontWeight: 600, fontFamily: 'inherit',
          }}>
            {saving ? 'Saving…' : '💾 Save config'}
          </button>
        </div>
      </div>

      {/* Global options */}
      <div style={{
        background: theme.bgSurface, border: `1px solid ${theme.border}`,
        borderRadius: 10, padding: '14px 16px', marginBottom: 18,
        display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(180px,1fr))', gap: 14,
      }}>
        <div>
          <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, marginBottom: 4, fontWeight: 500 }}>Results per search</div>
          <input type="number" min={1} max={20} value={cfg.max_results}
            onChange={e => setCfg(c => ({ ...c, max_results: +e.target.value }))}
            style={{ width: '100%', background: theme.bgInput, border: `1px solid ${theme.border}`, borderRadius: 7, padding: '7px 10px', color: theme.textPrimary, fontSize: theme.fsMd, outline: 'none', fontFamily: 'inherit' }} />
        </div>
        <div>
          <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, marginBottom: 4, fontWeight: 500 }}>Timeout (seconds)</div>
          <input type="number" min={3} max={60} value={cfg.timeout_s}
            onChange={e => setCfg(c => ({ ...c, timeout_s: +e.target.value }))}
            style={{ width: '100%', background: theme.bgInput, border: `1px solid ${theme.border}`, borderRadius: 7, padding: '7px 10px', color: theme.textPrimary, fontSize: theme.fsMd, outline: 'none', fontFamily: 'inherit' }} />
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'flex-end' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={cfg.fallback_enabled}
              onChange={e => setCfg(c => ({ ...c, fallback_enabled: e.target.checked }))} />
            <span style={{ fontSize: theme.fsSm, color: theme.textSecondary }}>Enable DuckDuckGo fallback</span>
          </label>
          <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 4 }}>
            Auto-switch to DuckDuckGo if the primary engine fails
          </div>
        </div>
      </div>

      {/* Active engine summary */}
      <div style={{
        background: `linear-gradient(135deg, ${theme.accentAlpha}, ${theme.bgSurface})`,
        border: `1px solid ${theme.accentBorder}`, borderRadius: 10,
        padding: '12px 16px', marginBottom: 18,
        display: 'flex', alignItems: 'center', gap: 12,
      }}>
        <span style={{ fontSize: 22 }}>
          {ENGINES.find(e => e.id === cfg.active_engine)?.icon || '🔍'}
        </span>
        <div>
          <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textAccent }}>
            Active engine: {ENGINES.find(e => e.id === cfg.active_engine)?.name || cfg.active_engine}
          </div>
          <div style={{ fontSize: theme.fsSm, color: theme.textMuted }}>
            {cfg.fallback_enabled ? '✓ DuckDuckGo fallback enabled' : '⚠ No fallback — primary engine failure will error'}
            &nbsp;·&nbsp; Max results {cfg.max_results} &nbsp;·&nbsp; Timeout {cfg.timeout_s}s
          </div>
        </div>
      </div>

      {/* Engine cards */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {ENGINES.map(engine => (
          <div key={engine.id}>
            <EngineCard
              engine={engine}
              isActive={cfg.active_engine === engine.id}
              isConfigured={isConfigured(engine)}
              config={cfg.engines[engine.id]}
              onSelect={id => setCfg(c => ({ ...c, active_engine: id }))}
              onFieldChange={setField}
            />
            {/* Test button + result */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '6px 14px 2px' }}>
              <button onClick={() => testEngine(engine.id)} disabled={testing === engine.id}
                style={{
                  background: 'none', border: `1px solid ${theme.border}`, borderRadius: 7,
                  padding: '3px 12px', cursor: 'pointer', fontSize: theme.fsSm,
                  color: theme.textSecondary, fontFamily: 'inherit',
                }}>
                {testing === engine.id ? 'Testing…' : '📡 Test'}
              </button>
              {testResults[engine.id] && (
                <span style={{
                  fontSize: theme.fsSm,
                  color: testResults[engine.id].ok ? theme.success : theme.danger,
                }}>
                  {testResults[engine.id].ok
                    ? `✓ ${testResults[engine.id].message || 'Connected'}`
                    : `✗ ${testResults[engine.id].error || 'Failed'}`}
                </span>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Footer note */}
      <div style={{
        marginTop: 20, padding: '12px 16px',
        background: theme.bgElevated, borderRadius: 9,
        fontSize: theme.fsSm, color: theme.textMuted, lineHeight: 1.6,
      }}>
        <strong style={{ color: theme.textSecondary }}>📌 Usage notes:</strong>
        All Skills, MCP tools, and Agent built-in search use this configuration.
        If the primary engine fails and fallback is enabled, the system automatically switches to DuckDuckGo.
        Changes take effect immediately — no restart required.
      </div>
    </div>
  );
}
