import { useState, useEffect } from "react";
import { theme } from "../../theme";

const API = "/api/settings";

function InputField({ label, value, onChange, type = "text", placeholder = "", hint = "" }) {
  return (
    <div style={{ marginBottom: 12 }}>
      <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, marginBottom: 4, fontWeight: 500 }}>
        {label}
        {hint && <span style={{ color: theme.textMuted, marginLeft: 4 }}>— {hint}</span>}
      </div>
      <input
        type={type} value={value}
        onChange={e => onChange(e.target.value)}
        placeholder={placeholder}
        style={{
          width: "100%", background: theme.bgInput,
          border: `1px solid ${theme.border}`,
          borderRadius: 7, padding: "8px 10px",
          color: theme.textPrimary, fontSize: theme.fsMd,
          outline: "none", boxSizing: "border-box",
          fontFamily: theme.fontSans, transition: "border-color 0.14s",
        }}
        onFocus={e => e.target.style.borderColor = theme.borderFocus}
        onBlur={e  => e.target.style.borderColor = theme.border}
      />
    </div>
  );
}

function ProviderEditor({ name, provider, onSave, onDelete, onTest, saving, testing }) {
  const [base_url, setBaseUrl] = useState(provider.base_url || "");
  const [api_key,  setApiKey]  = useState("");
  const [dirty,    setDirty]   = useState(false);

  const change = setter => v => { setter(v); setDirty(true); };

  const btnBase = {
    border: "none", borderRadius: 7, padding: "6px 14px",
    cursor: "pointer", fontSize: theme.fsSm, fontWeight: 600,
    fontFamily: theme.fontSans, transition: "all 0.13s",
  };

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 8 }}>
        <div>
          <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 3 }}>Base URL</div>
          <input value={base_url} onChange={e => change(setBaseUrl)(e.target.value)}
            style={{
              width: "100%", background: theme.bgInput,
              border: `1px solid ${theme.border}`, borderRadius: 7,
              padding: "7px 10px", color: theme.textPrimary,
              fontSize: theme.fsSm, boxSizing: "border-box", fontFamily: theme.fontSans,
              outline: "none", transition: "border-color 0.14s",
            }}
            onFocus={e => e.target.style.borderColor = theme.borderFocus}
            onBlur={e  => e.target.style.borderColor = theme.border}
          />
        </div>
        <div>
          <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 3 }}>
            API Key
            {provider.api_key && (
              <span style={{ color: theme.success, marginLeft: 4 }}>({provider.api_key})</span>
            )}
          </div>
          <input type="password" value={api_key} placeholder="Leave blank to keep unchanged"
            onChange={e => change(setApiKey)(e.target.value)}
            style={{
              width: "100%", background: theme.bgInput,
              border: `1px solid ${theme.border}`, borderRadius: 7,
              padding: "7px 10px", color: theme.textPrimary,
              fontSize: theme.fsSm, boxSizing: "border-box", fontFamily: theme.fontSans,
              outline: "none", transition: "border-color 0.14s",
            }}
            onFocus={e => e.target.style.borderColor = theme.borderFocus}
            onBlur={e  => e.target.style.borderColor = theme.border}
          />
        </div>
      </div>
      <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
        {dirty && (
          <button onClick={() => { onSave(name, { base_url, api_key }); setDirty(false); }}
            disabled={saving} style={{
              ...btnBase,
              background: saving ? theme.border : `linear-gradient(135deg,${theme.accent},${theme.accent})`,
              color: "#fff",
            }}>
            {saving ? "Saving…" : "💾 Save"}
          </button>
        )}
        <button onClick={() => onTest(name, api_key)} disabled={testing} style={{
          ...btnBase, background: theme.bgSurface,
          border: `1px solid ${theme.border}`,
          color: testing ? theme.textMuted : theme.textSecondary,
        }}>
          {testing ? "Testing…" : "📡 Test connection"}
        </button>
        <button onClick={() => onDelete(name)} style={{
          ...btnBase, marginLeft: "auto",
          background: theme.dangerBg,
          border: `1px solid ${theme.danger}44`,
          color: theme.danger,
        }}>🗑 Delete</button>
      </div>
    </div>
  );
}


export default function ApiSettings() {
  const [providers,    setProviders]    = useState({});
  const [routing,      setRouting]      = useState({});
  const [loading,      setLoading]      = useState(true);
  const [saving,       setSaving]       = useState("");
  const [testing,      setTesting]      = useState("");
  const [testResults,  setTestResults]  = useState({});
  const [addForm,      setAddForm]      = useState({ name: "", base_url: "", api_key: "", description: "" });
  const [showAdd,      setShowAdd]      = useState(false);

  useEffect(() => {
    fetch(`${API}/providers`)
      .then(r => r.json())
      .then(d => { setProviders(d.providers || {}); setRouting(d.model_routing || {}); })
      .finally(() => setLoading(false));
  }, []);

  const saveProvider = async (name, data) => {
    setSaving(name);
    await fetch(`${API}/providers/${name}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    // Re-fetch providers so badge + state reflects saved key immediately
    const d = await fetch(`${API}/providers`).then(r => r.json());
    setProviders(d.providers || {});
    setRouting(d.model_routing || {});
    setSaving("");

    // Issue 1 fix: if an API key was provided, kick a fresh model probe so the
    // Sidebar model dropdowns populate without requiring a page reload.
    // The backend PATCH already broadcasts config_reloaded via WS, but we also
    // hit /api/models?refresh=true here to warm the cache immediately.
    if (data.api_key) {
      // Warm the cache immediately, then notify Sidebar to re-render dropdown
      fetch("/api/models?refresh=true")
        .then(() => window.dispatchEvent(new CustomEvent('nexus:models_saved')))
        .catch(() => {});
    }
  };

  const deleteProvider = async (name) => {
    if (!confirm(`Delete provider "${name}"?`)) return;
    await fetch(`${API}/providers/${name}`, { method: "DELETE" });
    setProviders(p => { const n = {...p}; delete n[name]; return n; });
  };

  const testProvider = async (name, pendingKey = "") => {
    setTesting(name);
    const p = providers[name] || {};
    const res = await fetch(`${API}/providers/test`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider_name: name, base_url: p.base_url, api_key: pendingKey }),
    }).then(r => r.json());
    setTestResults(t => ({ ...t, [name]: res }));
    setTesting("");
    // If backend wrote live models into routing, refresh the sidebar model lists
    if (res.ok && res.models?.length) {
      fetch("/api/models?refresh=true")
        .then(() => window.dispatchEvent(new CustomEvent("nexus:models_saved")))
        .catch(() => {});
    }
  };

  const addProvider = async () => {
    if (!addForm.name || !addForm.base_url) return;
    await fetch(`${API}/providers`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(addForm),
    });
    setProviders(p => ({
      ...p,
      [addForm.name]: {
        base_url: addForm.base_url,
        api_key: addForm.api_key ? "••••••••" : "",
        api_key_set: !!addForm.api_key,
        description: addForm.description,
      },
    }));
    setAddForm({ name: "", base_url: "", api_key: "", description: "" });
    setShowAdd(false);
  };

  const reloadAll = async () => {
    await fetch("/api/config/reload", { method: "POST" });
    const d = await fetch(`${API}/providers`).then(r => r.json());
    setProviders(d.providers || {}); setRouting(d.model_routing || {});
  };

  if (loading) return (
    <div style={{ color: theme.textMuted, padding: 32, textAlign: "center", fontSize: theme.fsMd }}>Loading…</div>
  );

  const card = {
    background: theme.bg, border: `1px solid ${theme.border}`,
    borderRadius: 10, padding: "16px 18px", marginBottom: 14,
  };

  const btnStyle = {
    border: "none", borderRadius: 7, padding: "7px 14px", fontSize: theme.fsMd,
    fontWeight: 600, cursor: "pointer", fontFamily: theme.fontSans,
  };

  return (
    <div>
      {/* Header row */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
        <h3 style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary, margin: 0 }}>API Providers</h3>
        <div style={{ display: "flex", gap: 8 }}>
          <button onClick={reloadAll} style={{
            ...btnStyle, background: theme.bgSurface,
            border: `1px solid ${theme.border}`, color: theme.textSecondary,
          }}>🔄 Reload config</button>
          <button onClick={() => setShowAdd(s => !s)} style={{
            ...btnStyle,
            background: showAdd
              ? theme.bgSurface
              : `linear-gradient(135deg,${theme.accent},${theme.accent})`,
            color: showAdd ? theme.textSecondary : "#fff",
          }}>＋ Add Provider</button>
        </div>
      </div>
      <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 16, lineHeight: 1.6 }}>
        Configure the API Key and Base URL for each AI provider. Model routing is managed in model_routing.
      </div>

      {/* LiteLLM routing info box */}
      <div style={{
        background: theme.bgElevated, border: `1px solid ${theme.accent}44`,
        borderLeft: `3px solid ${theme.accent}`, borderRadius: 9,
        padding: "13px 16px", marginBottom: 20, fontSize: theme.fsSm,
        color: theme.textSecondary, lineHeight: 1.7,
      }}>
        <div style={{ fontWeight: 700, color: theme.textPrimary, marginBottom: 6, fontSize: theme.fsMd }}>
          ⚡ LiteLLM Model Routing
        </div>
        <div style={{ marginBottom: 8 }}>
          NexusFlow calls all models through the LiteLLM unified gateway. LiteLLM determines the routing format automatically from the <b>Base URL</b>:
        </div>
        <div style={{
          display: "grid", gridTemplateColumns: "auto 1fr auto",
          gap: "4px 12px", fontFamily: theme.fontMono, fontSize: theme.fsXs,
          background: theme.bg, border: `1px solid ${theme.border}`,
          borderRadius: 7, padding: "10px 12px",
        }}>
          {[
            ["deepseek",   "https://api.deepseek.com/v1",                     "deepseek/deepseek-chat"],
            ["openai",     "https://api.openai.com/v1",                        "openai/gpt-4o"],
            ["anthropic",  "https://api.anthropic.com",                        "anthropic/claude-3-5-sonnet-…"],
            ["gemini",     "https://generativelanguage.googleapis.com",         "gemini/gemini-2.0-flash"],
            ["Proxy/Relay",  "https://your-proxy.com/v1",                        "openai/<any-model>  (compatible format)"],
            ["moonshot",   "https://api.moonshot.cn/v1",                       "openai/moonshot-v1-8k"],
            ["z.ai(GLM)",  "https://open.bigmodel.cn/api/paas/v4",             "openai/glm-4-flash"],
          ].map(([prov, url, fmt]) => (
            [
              <span key={`p-${prov}`} style={{ color: theme.accent, fontWeight: 600 }}>{prov}</span>,
              <span key={`u-${prov}`} style={{ color: theme.textMuted }}>{url}</span>,
              <span key={`f-${prov}`} style={{ color: theme.success }}>→ {fmt}</span>,
            ]
          ))}
        </div>
        <div style={{ marginTop: 8, color: theme.textMuted }}>
          💡 <b>No need to add a provider prefix to model names</b> — NexusFlow automatically prepends the correct <code>provider/</code> prefix based on the Base URL before passing to LiteLLM.
          If using a proxy/relay API, the Base URL must end with <code>/v1</code>.
        </div>
      </div>

      {/* Add form */}
      {showAdd && (
        <div style={{ ...card, borderColor: `${theme.success}77`, borderLeft: `3px solid ${theme.success}` }}>
          <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary, marginBottom: 14 }}>
            Add New Provider
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
            <InputField label="Name (unique ID)" value={addForm.name}
              onChange={v => setAddForm(f => ({...f, name: v}))} placeholder="openai, deepseek…" />
            <InputField label="Description (optional)" value={addForm.description}
              onChange={v => setAddForm(f => ({...f, description: v}))} />
            <InputField label="Base URL" value={addForm.base_url}
              onChange={v => setAddForm(f => ({...f, base_url: v}))} placeholder="https://api.openai.com/v1" />
            <InputField label="API Key" value={addForm.api_key}
              onChange={v => setAddForm(f => ({...f, api_key: v}))} type="password" />
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 4 }}>
            <button onClick={addProvider} style={{
              ...btnStyle,
              background: `linear-gradient(135deg,${theme.success},#16a34a)`, color: "#fff",
            }}>Confirm</button>
            <button onClick={() => setShowAdd(false)} style={{
              ...btnStyle, background: theme.bgSurface,
              border: `1px solid ${theme.border}`, color: theme.textSecondary,
            }}>Cancel</button>
          </div>
        </div>
      )}

      {/* Provider cards */}
      {Object.entries(providers).map(([name, p]) => {
        const tr = testResults[name];
        return (
          <div key={name} style={card}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 14 }}>
              <div>
                <div style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary }}>{name}</div>
                {p.description && (
                  <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 2 }}>{p.description}</div>
                )}
              </div>
              <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap", justifyContent: "flex-end" }}>
                <span style={{
                  fontSize: theme.fsSm, padding: "2px 9px", borderRadius: 99, fontWeight: 600,
                  background: p.api_key_set ? theme.successBg : theme.dangerBg,
                  border: `1px solid ${p.api_key_set ? theme.successBorder : theme.danger+'44'}`,
                  color: p.api_key_set ? theme.success : theme.danger,
                }}>
                  {p.api_key_set ? "✓ Key set" : "⚠ Not configured"}
                </span>
                {tr && (
                  <span style={{
                    fontSize: theme.fsSm, padding: "2px 9px", borderRadius: 99, fontWeight: 600,
                    background: tr.ok ? theme.successBg : theme.dangerBg,
                    border: `1px solid ${tr.ok ? theme.successBorder : theme.danger+'44'}`,
                    color: tr.ok ? theme.success : theme.danger,
                    maxWidth: 280, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                  }} title={tr.message || tr.error || ""}>
                    {tr.ok
                      ? (tr.message || `✓ Connected (${tr.status})`)
                      : `✗ ${tr.message || tr.error || "Connection failed"}`}
                  </span>
                )}
              </div>
            </div>
            {/* Discovered models list */}
            {tr?.ok && tr.models?.length > 0 && (
              <div style={{ marginBottom: 12 }}>
                <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 6, fontWeight: 600 }}>
                  Models discovered and registered in routing table ({tr.models.length}):
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                  {tr.models.map(m => (
                    <span key={m} style={{
                      fontSize: theme.fsSm, padding: "2px 8px", borderRadius: 6, fontFamily: "monospace",
                      background: theme.inputBg, border: `1px solid ${theme.border}`,
                      color: theme.textSecondary,
                    }}>{m}</span>
                  ))}
                </div>
              </div>
            )}
            <ProviderEditor
              name={name} provider={p}
              onSave={saveProvider} onDelete={deleteProvider} onTest={testProvider}
              saving={saving === name} testing={testing === name}
            />
          </div>
        );
      })}

      {/* Model routing table */}
      {Object.keys(routing).length > 0 && (
        <div style={{ ...card, borderLeft: `3px solid ${theme.accent}` }}>
          <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary, marginBottom: 10 }}>
            Model routing (model_routing)
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill,minmax(200px,1fr))", gap: 6 }}>
            {Object.entries(routing).map(([model, prov]) => (
              <div key={model} style={{
                fontSize: theme.fsSm, padding: "4px 8px", borderRadius: 6,
                background: theme.bg, border: `1px solid ${theme.border}`,
                display: "flex", gap: 6, alignItems: "center",
              }}>
                <span style={{ color: theme.textPrimary, fontFamily: theme.fontMono, fontWeight: 600 }}>{model}</span>
                <span style={{ color: theme.textMuted }}>→</span>
                <span style={{ color: theme.accent }}>{prov}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
