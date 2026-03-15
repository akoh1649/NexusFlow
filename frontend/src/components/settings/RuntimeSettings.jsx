/**
 * RuntimeSettings.jsx — Runtime Extensions面板
 *
 * 集中管理通过环境变量/后端 API 配置的可选功能：
 *   • Tavily 搜索（tavily-python）
 *   • LiteLLM 日志级别
 *
 * 后端接口: GET/PATCH /api/settings/runtime
 */

import { useState, useEffect } from "react";
import { theme } from "../../theme";

const API = "/api/settings/runtime";

// ── 通用字段组件 ──────────────────────────────────────────────────────────────
function Field({ label, note, children }) {
  return (
    <div style={{ marginBottom: 14 }}>
      <div style={{ fontSize: theme.fsSm, fontWeight: 600, color: theme.textSecondary, marginBottom: 3 }}>
        {label}
      </div>
      {children}
      {note && (
        <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 4, lineHeight: 1.5 }}>
          {note}
        </div>
      )}
    </div>
  );
}

function TextInput({ value, onChange, placeholder = "", password = false }) {
  return (
    <input
      type={password ? "password" : "text"}
      value={value}
      onChange={e => onChange(e.target.value)}
      placeholder={placeholder}
      style={{
        width: "100%", background: theme.bgInput,
        border: `1px solid ${theme.border}`, borderRadius: 7,
        padding: "7px 10px", color: theme.textPrimary,
        fontSize: theme.fsSm, fontFamily: theme.fontSans,
        boxSizing: "border-box", outline: "none",
        transition: "border-color 0.14s",
      }}
      onFocus={e => e.target.style.borderColor = theme.borderFocus}
      onBlur={e  => e.target.style.borderColor = theme.border}
    />
  );
}

function Toggle({ checked, onChange, label }) {
  return (
    <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer", userSelect: "none" }}>
      <div
        onClick={() => onChange(!checked)}
        style={{
          width: 36, height: 20, borderRadius: 10,
          background: checked ? theme.accent : theme.border,
          position: "relative", transition: "background 0.2s", flexShrink: 0,
          cursor: "pointer",
        }}
      >
        <div style={{
          position: "absolute", top: 2, left: checked ? 18 : 2,
          width: 16, height: 16, borderRadius: "50%",
          background: "#fff", transition: "left 0.2s",
          boxShadow: "0 1px 3px rgba(0,0,0,0.3)",
        }} />
      </div>
      <span style={{ fontSize: theme.fsSm, color: theme.textSecondary }}>{label}</span>
    </label>
  );
}

// ── Section 容器 ──────────────────────────────────────────────────────────────
function Section({ icon, title, subtitle, children, accentColor }) {
  const color = accentColor || theme.accent;
  return (
    <div style={{
      background: theme.bg, border: `1px solid ${theme.border}`,
      borderLeft: `3px solid ${color}`, borderRadius: 10,
      padding: "16px 18px", marginBottom: 14,
    }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
        <span style={{ fontSize: 18 }}>{icon}</span>
        <span style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary }}>{title}</span>
        <span style={{
          fontSize: theme.fsXs, padding: "1px 7px", borderRadius: 99,
          background: `${color}22`, color, fontWeight: 600, border: `1px solid ${color}44`,
        }}>optional</span>
      </div>
      {subtitle && (
        <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 14, lineHeight: 1.6 }}>
          {subtitle}
        </div>
      )}
      {children}
    </div>
  );
}

// ── 主组件 ────────────────────────────────────────────────────────────────────
export default function RuntimeSettings() {
  const [cfg,     setCfg]     = useState(null);
  const [dirty,   setDirty]   = useState(false);
  const [saving,  setSaving]  = useState(false);
  const [saved,   setSaved]   = useState(false);
  const [error,   setError]   = useState("");

  useEffect(() => {
    fetch(API)
      .then(r => r.json())
      .then(d => setCfg(d))
      .catch(() => setCfg({
                litellm_log: "ERROR",
      }));
  }, []);

  const set = (key) => (val) => {
    setCfg(c => ({ ...c, [key]: val }));
    setDirty(true);
    setSaved(false);
  };

  const save = async () => {
    setSaving(true);
    setError("");
    try {
      const r = await fetch(API, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(cfg),
      });
      if (!r.ok) throw new Error(await r.text());
      setSaved(true);
      setDirty(false);
      setTimeout(() => setSaved(false), 2500);
    } catch (e) {
      setError(e.message || "Save failed");
    } finally {
      setSaving(false);
    }
  };

  if (!cfg) return (
    <div style={{ color: theme.textMuted, padding: 32, textAlign: "center" }}>Loading…</div>
  );

  const btnBase = {
    border: "none", borderRadius: 7, padding: "7px 18px",
    fontSize: theme.fsSm, fontWeight: 600, cursor: "pointer",
    fontFamily: theme.fontSans, transition: "all 0.13s",
  };

  return (
    <div>
      {/* Header */}
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
        <h3 style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary, margin: 0 }}>
          Runtime Extensions
        </h3>
        <button
          onClick={save}
          disabled={!dirty || saving}
          style={{
            ...btnBase,
            background: !dirty ? theme.bgSurface : `linear-gradient(135deg,${theme.accent},${theme.accent})`,
            color: !dirty ? theme.textMuted : "#fff",
            border: `1px solid ${!dirty ? theme.border : "transparent"}`,
            opacity: saving ? 0.7 : 1,
          }}
        >
          {saving ? "Saving…" : saved ? "✓ Saved" : "💾 Save"}
        </button>
      </div>
      <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 20, lineHeight: 1.6 }}>
        These are all <b>optional modules</b>. If not configured, the system skips them silently without affecting core functionality. Changes take effect after restarting the server.
      </div>

      {error && (
        <div style={{
          background: theme.dangerBg, border: `1px solid ${theme.danger}44`,
          borderRadius: 8, padding: "10px 14px", marginBottom: 14,
          fontSize: theme.fsSm, color: theme.danger,
        }}>{error}</div>
      )}

      {/* ── Tavily Search ─────────────────────────────────────────────── */}
      <Section
        icon="🔍" title="Tavily Search Enhancement"
        accentColor="#0ea5e9"
        subtitle="Tavily is an AI-optimised search API that delivers better quality results than DuckDuckGo. The search_web() tool prioritises Tavily when configured. Free tier: 1 000 queries/month."
      >
        <Field
          label="TAVILY_API_KEY"
          note={<>Register at <a href="https://tavily.com" target="_blank" rel="noreferrer" style={{ color: theme.accent }}>tavily.com</a> to get a key. Falls back to DuckDuckGo HTML scraping when empty.</>}
        >
          <TextInput password value={cfg.tavily_api_key || ""} onChange={set("tavily_api_key")}
            placeholder="tvly-…" />
        </Field>
        <div style={{
          background: theme.bgElevated, border: `1px solid ${theme.border}`,
          borderRadius: 7, padding: "9px 12px",
          fontSize: theme.fsXs, color: theme.textMuted, lineHeight: 1.7,
        }}>
          <b>search_web() engine priority:</b><br />
          Tavily → Serper → Bing Azure → Brave → Search settings UI → DuckDuckGo HTML
        </div>
      </Section>

      {/* ── LiteLLM Debug ─────────────────────────────────────────────── */}
      <Section
        icon="⚡" title="LiteLLM Gateway Debug"
        accentColor={theme.textMuted}
        subtitle="Control LiteLLM log verbosity. DEBUG mode outputs full request/response payloads, useful for diagnosing routing and model name errors."
      >
        <Field label="LITELLM_LOG level" note="Recommended: keep at ERROR for production; switch to DEBUG when diagnosing issues.">
          <select
            value={cfg.litellm_log || "ERROR"}
            onChange={e => set("litellm_log")(e.target.value)}
            style={{
              background: theme.bgInput, border: `1px solid ${theme.border}`,
              borderRadius: 7, padding: "7px 10px", color: theme.textPrimary,
              fontSize: theme.fsSm, fontFamily: theme.fontSans, outline: "none",
              cursor: "pointer",
            }}
          >
            {["ERROR", "WARNING", "INFO", "DEBUG"].map(l => (
              <option key={l} value={l}>{l}</option>
            ))}
          </select>
        </Field>
      </Section>

      {/* ── H4: Swarm Timeout ─────────────────────────────────────────── */}
      <Section
        icon="🌐" title="Swarm Timeout"
        accentColor={theme.info}
        subtitle="Sets the forced-stop timeout for Swarm On-time mode. If no task updates occur within this window, the Swarm automatically terminates to free resources."
      >
        <Field
          label="Swarm silence timeout — NEXUS_SWARM_SILENCE_TIMEOUT (seconds)"
          note="Force-terminates the Swarm if no progress is detected within this window. Default: 1500 s (25 min). Recommended for production: 600 s (10 min). Minimum: 300 s. Takes effect after restart (env var)."
        >
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <input
              type="number" min={300} max={3600} step={60}
              value={cfg.swarm_silence_timeout ?? 1500}
              onChange={e => set("swarm_silence_timeout")(Math.max(300, parseInt(e.target.value) || 1500))}
              style={{
                width: 100, background: theme.bgInput,
                border: `1px solid ${theme.border}`, borderRadius: 7,
                padding: "7px 10px", color: theme.textPrimary,
                fontSize: theme.fsSm, fontFamily: theme.fontSans, outline: "none",
              }}
              onFocus={e => e.target.style.borderColor = theme.borderFocus}
              onBlur={e  => e.target.style.borderColor = theme.border}
            />
            <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>
              = {Math.round((cfg.swarm_silence_timeout ?? 1500) / 60)} min
            </span>
          </div>
        </Field>
        <Field
          label="Presets"
          note=""
        >
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {[
              { label: "Fast 5 min", value: 300 },
              { label: "Standard 10 min", value: 600 },
              { label: "Research 20 min", value: 1200 },
              { label: "Deep 25 min", value: 1500 },
            ].map(p => (
              <button key={p.value}
                onClick={() => { set("swarm_silence_timeout")(p.value); }}
                style={{
                  padding: "4px 10px", borderRadius: 6, cursor: "pointer",
                  border: `1px solid ${(cfg.swarm_silence_timeout ?? 1500) === p.value ? theme.accentBorder : theme.border}`,
                  background: (cfg.swarm_silence_timeout ?? 1500) === p.value ? theme.accentDim : theme.bgSurface,
                  color: (cfg.swarm_silence_timeout ?? 1500) === p.value ? theme.accent : theme.textMuted,
                  fontSize: theme.fsXs, fontFamily: theme.fontSans, fontWeight: 500,
                }}>{p.label}</button>
            ))}
          </div>
        </Field>
      </Section>
    </div>
  );
}
