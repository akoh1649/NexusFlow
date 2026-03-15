import { useState, useEffect } from "react";
import { theme } from "../../theme";

const API = "/api/skills";

export default function SkillSettings() {
  const [skills,   setSkills]   = useState([]);
  const [loading,  setLoading]  = useState(true);
  const [selected, setSelected] = useState(null);
  const [detail,   setDetail]   = useState(null);

  useEffect(() => {
    fetch(API).then(r => r.json())
      .then(d => setSkills(d.skills || []))
      .finally(() => setLoading(false));
  }, []);

  const loadSkill = async (name) => {
    if (selected === name) { setSelected(null); setDetail(null); return; }
    setSelected(name);
    const d = await fetch(`${API}/${name}`).then(r => r.json());
    setDetail(d);
  };

  const refresh = async () => {
    setLoading(true);
    await fetch(`${API}/refresh`, { method: "POST" });
    const d = await fetch(API).then(r => r.json());
    setSkills(d.skills || []);
    setLoading(false);
  };

  if (loading) return (
    <div style={{ color: theme.textMuted, padding: 32, textAlign: "center", fontSize: theme.fsMd }}>
      Loading…
    </div>
  );

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
        <h3 style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary, margin: 0 }}>
          Installed Skills ({skills.length})
        </h3>
        <button onClick={refresh} style={{
          background: theme.bgSurface, border: `1px solid ${theme.border}`,
          borderRadius: 7, padding: "6px 14px", color: theme.textSecondary,
          cursor: "pointer", fontSize: theme.fsMd, fontWeight: 600,
          fontFamily: theme.fontSans, transition: "all 0.13s",
        }}
        onMouseEnter={e => { e.currentTarget.style.background = theme.bgHover; e.currentTarget.style.color = theme.textPrimary; }}
        onMouseLeave={e => { e.currentTarget.style.background = theme.bgSurface; e.currentTarget.style.color = theme.textSecondary; }}
        >🔄 Rescan</button>
      </div>
      <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 20, lineHeight: 1.6 }}>
        Skills provide workflow guidance to agents. Each Skill is a self-contained folder with an instruction file.
      </div>

      {skills.length === 0 && (
        <div style={{
          color: theme.textMuted, textAlign: "center", padding: 32, fontSize: theme.fsMd,
          background: theme.bgSurface, borderRadius: 10,
          border: `1px dashed ${theme.border}`,
        }}>
          No Skills found. Check the skills/ directory structure.
        </div>
      )}

      {skills.map(s => (
        <div key={s.name}
          style={{
            background: theme.bg,
            border: `1px solid ${selected === s.name ? theme.accent : theme.border}`,
            borderLeft: `3px solid ${selected === s.name ? theme.accent : theme.border}`,
            borderRadius: 10, padding: 14, marginBottom: 8,
            cursor: "pointer", transition: "all 0.15s",
          }}
          onClick={() => loadSkill(s.name)}
          onMouseEnter={e => { if (selected !== s.name) e.currentTarget.style.borderColor = theme.textMuted; }}
          onMouseLeave={e => { if (selected !== s.name) e.currentTarget.style.borderColor = theme.border; }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <div style={{ fontSize: theme.fsMd, color: theme.accent, fontWeight: 700 }}>⚡ {s.name}</div>
              <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 3 }}>{s.description}</div>
            </div>
            <span style={{ fontSize: theme.fsSm, color: theme.textMuted, marginLeft: 12 }}>
              {selected === s.name ? "▲" : "▼"}
            </span>
          </div>

          {selected === s.name && detail && (
            <div style={{
              marginTop: 12, padding: "10px 12px",
              background: theme.bg,
              borderRadius: 8, fontSize: theme.fsSm,
              color: theme.textSecondary,
              fontFamily: theme.fontMono,
              whiteSpace: "pre-wrap",
              maxHeight: 300, overflow: "auto",
              lineHeight: 1.65,
              border: `1px solid ${theme.border}`,
            }}>
              {detail.instructions?.slice(0, 1200) || "No instructions found"}
              {(detail.instructions?.length || 0) > 1200 && "\n\n… [Content truncated]"}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
