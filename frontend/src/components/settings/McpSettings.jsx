import { useState, useEffect } from "react";
import { theme } from "../../theme";

const API = "/api/mcp";

export default function McpSettings() {
  const [servers, setServers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showAdd, setShowAdd] = useState(false);
  const [addForm, setAddForm] = useState({
    name: "", command: "", args: "", description: "", type: "stdio", url: "",
  });

  const load = () => {
    fetch(`${API}/servers`).then(r => r.json())
      .then(d => setServers(d.servers || []))
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  const toggle = async (name, enabled) => {
    const d = await fetch(`${API}/servers/${name}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    }).then(r => r.json());
    setServers(d.servers || []);
  };

  const del = async (name) => {
    if (!confirm(`Delete MCP Server "${name}"?`)) return;
    const d = await fetch(`${API}/servers/${name}`, { method: "DELETE" }).then(r => r.json());
    setServers(d.servers || []);
  };

  const reload = async () => {
    setLoading(true);
    const d = await fetch(`${API}/reload`, { method: "POST" }).then(r => r.json());
    setServers(d.servers || []);
    setLoading(false);
  };

  const addServer = async () => {
    if (!addForm.name) return;
    const body = {
      name: addForm.name, description: addForm.description, type: addForm.type,
      command: addForm.command, url: addForm.url,
      args: addForm.args ? addForm.args.split(" ") : [],
    };
    const d = await fetch(`${API}/servers`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(r => r.json());
    setServers(d.servers || []);
    setAddForm({ name: "", command: "", args: "", description: "", type: "stdio", url: "" });
    setShowAdd(false);
  };

  if (loading) return (
    <div style={{ color: theme.textMuted, padding: 32, textAlign: "center", fontSize: theme.fsMd }}>Loading…</div>
  );

  const card = {
    background: theme.bg, border: `1px solid ${theme.border}`,
    borderRadius: 10, padding: 16, marginBottom: 10,
  };
  const inputStyle = {
    width: "100%", background: theme.bgInput, border: `1px solid ${theme.border}`,
    borderRadius: 7, padding: "7px 10px", color: theme.textPrimary,
    fontSize: theme.fsSm, boxSizing: "border-box", fontFamily: theme.fontSans,
    outline: "none", transition: "border-color 0.14s",
  };
  const btnStyle = {
    border: "none", borderRadius: 7, padding: "6px 14px",
    cursor: "pointer", fontSize: theme.fsMd, fontWeight: 600, fontFamily: theme.fontSans,
  };

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
        <h3 style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary, margin: 0 }}>MCP Servers</h3>
        <div style={{ display: "flex", gap: 8 }}>
          <button onClick={reload} style={{
            ...btnStyle, background: theme.bgSurface,
            border: `1px solid ${theme.border}`, color: theme.textSecondary,
          }}>🔄 Reconnect all</button>
          <button onClick={() => setShowAdd(s => !s)} style={{
            ...btnStyle,
            background: showAdd
              ? theme.bgSurface
              : `linear-gradient(135deg,${theme.accent},${theme.accent})`,
            color: showAdd ? theme.textSecondary : "#fff",
          }}>＋ Add</button>
        </div>
      </div>
      <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 20, lineHeight: 1.6 }}>
        MCP (Model Context Protocol) servers provide additional tools to agents. Changes take effect on the next run.
      </div>

      {showAdd && (
        <div style={{ ...card, borderLeft: `3px solid ${theme.success}`, borderColor: `${theme.success}55` }}>
          <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary, marginBottom: 12 }}>
            Add MCP Server
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            {[
              { key: "name", label: "Name", placeholder: "my-server" },
              { key: "description", label: "Description", placeholder: "Optional" },
              { key: "command", label: "Command", placeholder: "npx / python" },
              { key: "args", label: "Args (space-separated)", placeholder: "-y @mcp/server-name" },
            ].map(f => (
              <div key={f.key}>
                <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 3, fontWeight: 500 }}>{f.label}</div>
                <input value={addForm[f.key]}
                  onChange={e => setAddForm(a => ({...a, [f.key]: e.target.value}))}
                  placeholder={f.placeholder}
                  style={inputStyle}
                  onFocus={e => e.target.style.borderColor = theme.borderFocus}
                  onBlur={e  => e.target.style.borderColor = theme.border}
                />
              </div>
            ))}
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <button onClick={addServer} style={{
              ...btnStyle,
              background: `linear-gradient(135deg,${theme.success},#16a34a)`, color: "#fff",
            }}>Add</button>
            <button onClick={() => setShowAdd(false)} style={{
              ...btnStyle, background: theme.bgSurface,
              border: `1px solid ${theme.border}`, color: theme.textSecondary,
            }}>Cancel</button>
          </div>
        </div>
      )}

      {servers.length === 0 && (
        <div style={{
          color: theme.textMuted, fontSize: theme.fsMd, textAlign: "center", padding: 32,
          background: theme.bgSurface, borderRadius: 10, border: `1px dashed ${theme.border}`,
        }}>
          No MCP servers configured. Add one above or edit mcp_servers.json directly.
        </div>
      )}

      {servers.map(s => (
        <div key={s.name} style={card}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary }}>{s.name}</div>
              {s.description && (
                <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 2 }}>{s.description}</div>
              )}
              {s.tools_count !== undefined && (
                <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, marginTop: 2 }}>
                  🔧 {s.tools_count} tools
                </div>
              )}
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <span style={{
                fontSize: theme.fsSm, padding: "3px 9px", borderRadius: 99, fontWeight: 600,
                background: (s.status || (s.connected ? 'connected' : 'disconnected')) === 'connected' ? theme.successBg
                          : ['not_installed','disabled'].includes(s.status) ? theme.bgElevated
                          : "#fff0f0",
                border: `1px solid ${
                  (s.status || (s.connected ? 'connected' : 'disconnected')) === 'connected' ? theme.successBorder
                : ['not_installed','disabled'].includes(s.status) ? theme.border
                : theme.danger+'44'}`,
                color: (s.status || (s.connected ? 'connected' : 'disconnected')) === 'connected' ? theme.success
                     : ['not_installed','disabled'].includes(s.status) ? theme.textMuted
                     : theme.danger,
              }}>
                { (s.status || (s.connected ? 'connected' : 'disconnected')) === 'connected' ? "✓ Connected"
                : s.status === 'not_installed' ? "⚠ Not installed"
                : s.status === 'disabled'      ? "— Disabled"
                : "✗ Disconnected" }
              </span>
              <label style={{ display: "flex", alignItems: "center", gap: 5, cursor: "pointer" }}>
                <input type="checkbox" checked={s.enabled}
                  onChange={e => toggle(s.name, e.target.checked)}
                  style={{ accentColor: theme.accent, width: 14, height: 14 }}
                />
                <span style={{ fontSize: theme.fsSm, color: theme.textSecondary }}>Enable</span>
              </label>
              <button onClick={() => del(s.name)} style={{
                background: "none", border: `1px solid ${theme.danger}44`,
                borderRadius: 6, color: theme.danger, cursor: "pointer",
                fontSize: theme.fsMd, padding: "3px 8px",
              }}>🗑</button>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
