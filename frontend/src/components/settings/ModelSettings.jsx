/**
 * ModelSettings — model assignment per mode.
 * Consumes constants/modes.js (MODES, SWARM_MODEL_FIELDS) and api.js.
 */
import { useState, useEffect } from 'react';
import { MODES, SWARM_MODEL_FIELDS } from '../../constants/modes';
import { api } from '../../api';
import { theme } from '../../theme';

const SECTIONS = [
  ...MODES.filter(m => !m.id.startsWith('swarm') && m.modelFields).map(m => ({
    id:     m.id,
    label:  `${m.icon} ${m.label} Mode`,
    color:  m.color,
    desc:   m.description,
    fields: m.modelFields,
  })),
  {
    id:     'swarm',
    label:  '🌐 Swarm Mode',
    color:  '#2563eb',
    desc:   'DAG parallel execution (Off-time / On-time) — fully independent configuration',
    fields: SWARM_MODEL_FIELDS,
  },
];

export default function ModelSettings() {
  const [config,  setConfig]  = useState({});
  const [loading, setLoading] = useState(true);
  const [saving,  setSaving]  = useState(false);
  const [saved,   setSaved]   = useState(false);
  const [models,  setModels]  = useState([]);

  useEffect(() => {
    Promise.all([api.models.get(), api.models.list()])
      .then(([mc, ml]) => {
        const flat = {};
        if (mc.agent)  { flat.agent_coordinator = mc.agent.coordinator; flat.agent_manager = mc.agent.manager; flat.agent_worker = mc.agent.worker; }
        if (mc.chat)   { flat.chat = mc.chat.model; }
        if (mc.skill)  { flat.skill_coordinator = mc.skill.coordinator; flat.skill_manager = mc.skill.manager; flat.skill_worker = mc.skill.worker; }
        if (mc.swarm)  { flat.swarm_planner = mc.swarm.planner; flat.swarm_manager = mc.swarm.manager; flat.swarm_worker = mc.swarm.worker; }
        setConfig(flat);
        setModels(ml.models || []);
      })
      .finally(() => setLoading(false));
  }, []);

  const save = async () => {
    setSaving(true);
    await api.models.save(config);
    setSaving(false); setSaved(true);
    setTimeout(() => setSaved(false), 2500);
    window.dispatchEvent(new CustomEvent('nexus:models_saved'));
  };

  if (loading) return <div style={{ color: theme.textMuted, padding: 32, textAlign: 'center', fontSize: theme.fsMd }}>Loading model configuration…</div>;

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
        <h3 style={{ fontSize: theme.fsLg, fontWeight: 700, color: theme.textPrimary, margin: 0 }}>Model Assignment</h3>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {saved && <span style={{ fontSize: theme.fsSm, color: theme.success, fontWeight: 600 }}>✓ Saved</span>}
          <button onClick={save} disabled={saving} style={{ background: saving ? theme.border : `linear-gradient(135deg,${theme.accent},${theme.accent})`, border: 'none', borderRadius: 8, padding: '7px 18px', color: '#fff', cursor: saving ? 'default' : 'pointer', fontSize: theme.fsMd, fontWeight: 600, fontFamily: theme.fontSans, transition: 'all 0.15s' }}>
            {saving ? 'Saving…' : '💾 Save all changes'}
          </button>
        </div>
      </div>

      <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, marginBottom: 20, lineHeight: 1.6, padding: '10px 14px', background: theme.bgSurface, border: `1px solid ${theme.border}`, borderRadius: 8 }}>
        Each mode has a fully independent model configuration. The dropdown shows suggestions, but you can <strong style={{ color: theme.textPrimary }}>type any model ID directly</strong> (e.g. <code style={{ color: theme.accent, fontFamily: theme.fontMono }}>gpt-4.1</code>, <code style={{ color: theme.accent, fontFamily: theme.fontMono }}>glm-4.7</code>, <code style={{ color: theme.accent, fontFamily: theme.fontMono }}>my-custom-model</code>) — the system routes by provider automatically.
      </div>

      {SECTIONS.map(section => (
        <div key={section.id} style={{ background: theme.bg, border: `1px solid ${theme.border}`, borderLeft: `3px solid ${section.color}`, borderRadius: 10, padding: '16px 18px', marginBottom: 14 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
            <span style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary }}>{section.label}</span>
            <span style={{ fontSize: theme.fsXs, fontWeight: 700, padding: '1px 7px', borderRadius: 99, background: theme.bgSurface, color: theme.textSecondary, border: `1px solid ${theme.border}` }}>independent</span>
          </div>
          <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginBottom: 14 }}>{section.desc}</div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(200px,1fr))', gap: 12 }}>
            {section.fields.map(field => (
              <div key={field.key}>
                <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, marginBottom: 4, fontWeight: 500 }}>
                  {field.label}<span style={{ color: theme.textMuted, marginLeft: 4 }}>— {field.hint}</span>
                </div>
                <input
                  list={`mdl-${field.key}`}
                  value={config[field.key] || ''}
                  onChange={e => setConfig(c => ({ ...c, [field.key]: e.target.value }))}
                  style={{ width: '100%', background: theme.bgInput, border: `1px solid ${theme.border}`, borderRadius: 7, padding: '8px 10px', color: theme.textPrimary, fontSize: theme.fsMd, outline: 'none', boxSizing: 'border-box', fontFamily: theme.fontSans, transition: 'border-color 0.14s' }}
                  onFocus={e => { e.target.style.borderColor = theme.borderFocus; e.target.style.boxShadow = `0 0 0 2px ${theme.accent}18`; }}
                  onBlur={e  => { e.target.style.borderColor = theme.border; e.target.style.boxShadow = 'none'; }}
                  placeholder="Type any model ID, or pick from suggestions…"
                />
                <datalist id={`mdl-${field.key}`}>
                  {models.map(m => <option key={m} value={m} />)}
                </datalist>
              </div>
            ))}
          </div>
        </div>
      ))}

      {models.length > 0 && (
        <div style={{ fontSize: theme.fsSm, color: theme.textMuted, marginTop: 4 }}>
          💡 Suggested models ({models.length} available): {models.slice(0, 8).join(', ')}{models.length > 8 ? ` …+${models.length - 8} more` : ''} — or type any custom model ID
        </div>
      )}
    </div>
  );
}
