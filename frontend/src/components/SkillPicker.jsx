/**
 * SkillPicker — Skill selection panel with built-in SkillBuilder tab.
 *
 * Tabs:
 *   "选择 Skills" — existing multi-select grid (unchanged)
 *   "构建新 Skill" — SkillBuilder (file upload / text → LLM → save)
 */
import { useEffect, useState, useCallback } from 'react';
import { getSkillMeta } from '../constants/skills';
import { api } from '../api';
import { theme } from '../theme';
import { Dots } from '../ui';
import { SkillBuilder } from './SkillBuilder';

const SK = {
  amber:       '#b05d0f',
  amberBg:     'rgba(176,93,15,0.09)',
  amberBorder: 'rgba(176,93,15,0.28)',
};

// ── Individual skill card ─────────────────────────────────────────────────────
function SkillCard({ skill, selected, onToggle }) {
  const [hov, setHov] = useState(false);
  const { icon, color } = getSkillMeta(skill.name);

  return (
    <button
      onClick={() => onToggle(skill.name)}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        display: 'flex', gap: 10, alignItems: 'flex-start', padding: '10px 12px',
        borderRadius: 11, cursor: 'pointer', textAlign: 'left', fontFamily: 'inherit',
        border: `1.5px solid ${selected ? color + 'cc' : hov ? color + '66' : theme.border}`,
        background: selected ? `${color}15` : hov ? `${color}08` : theme.bg,
        transition: 'all 0.14s', position: 'relative',
        boxShadow: selected ? `0 2px 12px ${color}28` : hov ? theme.shadow : 'none',
      }}
    >
      {/* Check mark */}
      <div style={{
        position: 'absolute', top: 6, right: 8, width: 16, height: 16,
        borderRadius: '50%', background: selected ? color : theme.border,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        fontSize: theme.fsXs, color: selected ? '#fff' : 'transparent', transition: 'all 0.13s',
      }}>
        {selected ? '✓' : ''}
      </div>
      <div style={{
        width: 32, height: 32, borderRadius: 8, flexShrink: 0,
        background: `${color}15`, border: `1px solid ${color}33`,
        display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: theme.fsXl,
      }}>{icon}</div>
      <div style={{ minWidth: 0, flex: 1, paddingRight: 14 }}>
        <div style={{ fontSize: theme.fsSm, fontWeight: 700, marginBottom: 2,
          color: selected || hov ? color : theme.textPrimary }}>
          {skill.name}
        </div>
        <div style={{ fontSize: theme.fsSm, color: theme.textMuted, lineHeight: 1.45,
          overflow: 'hidden', display: '-webkit-box',
          WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>
          {skill.description}
        </div>
      </div>
    </button>
  );
}

// ── Skill list tab ────────────────────────────────────────────────────────────
function SkillListTab({ selectedSkills, onToggle, refreshKey }) {
  const [skills,  setSkills]  = useState([]);
  const [loading, setLoading] = useState(true);
  const [error,   setError]   = useState(null);

  const load = useCallback(() => {
    setLoading(true);
    api.skills.list()
      .then(d => { setSkills(d.skills || []); setLoading(false); })
      .catch(() => { setError('加载失败，请确认后端已启动'); setLoading(false); });
  }, []);

  useEffect(() => { load(); }, [load, refreshKey]);

  if (loading) return <div style={{ textAlign: 'center', padding: '24px 0' }}><Dots /></div>;
  if (error)   return <div style={{ textAlign: 'center', padding: '20px 0', fontSize: theme.fsSm, color: theme.danger }}>{error}</div>;
  if (!skills.length) return (
    <div style={{ textAlign: 'center', padding: '20px 0', fontSize: theme.fsSm, color: theme.textMuted, lineHeight: 1.7 }}>
      暂无可用 Skills<br />
      <span style={{ fontSize: theme.fsSm }}>切换到「构建新 Skill」标签，从文件或文本生成一个</span>
    </div>
  );

  return (
    <>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(210px,1fr))', gap: 8 }}>
        {skills.map(s => (
          <SkillCard key={s.name} skill={s} selected={selectedSkills.includes(s.name)} onToggle={onToggle} />
        ))}
      </div>
      <div style={{
        marginTop: 11, paddingTop: 9, borderTop: `1px solid ${theme.border}`,
        fontSize: theme.fsXs, color: theme.textMuted, display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap',
      }}>
        <span>💡</span>
        <span>可选择多个 Skills — 它们将一起注入执行上下文</span>
        {selectedSkills.length > 0 && (
          <span style={{ color: theme.accent, fontWeight: 600 }}>· 已选: {selectedSkills.join(', ')}</span>
        )}
      </div>
    </>
  );
}

// ── Main SkillPicker ──────────────────────────────────────────────────────────
export function SkillPicker({ selectedSkills = [], onToggle, onClose }) {
  const [tab,        setTab]        = useState('list');   // 'list' | 'build'
  const [refreshKey, setRefreshKey] = useState(0);
  const [newSkill,   setNewSkill]   = useState('');       // highlights freshly saved skill

  const handleSkillSaved = useCallback((name) => {
    setNewSkill(name);
    setRefreshKey(k => k + 1);
    // Auto-select the newly created skill
    if (!selectedSkills.includes(name)) onToggle(name);
    // Switch back to list tab after a beat
    setTimeout(() => setTab('list'), 400);
  }, [selectedSkills, onToggle]);

  return (
    <div style={{
      position: 'absolute', bottom: '100%', left: 0, right: 0, marginBottom: 8, zIndex: 200,
      background: theme.bg, border: `1px solid ${theme.border}`,
      borderRadius: 16, boxShadow: '0 -6px 32px rgba(0,0,0,0.12)',
      overflow: 'hidden', animation: 'slideUp 0.17s ease',
      display: 'flex', flexDirection: 'column', maxHeight: '75vh',
    }}>

      {/* ── Header ────────────────────────────────────────────────────────── */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8, padding: '10px 14px',
        background: theme.bgSurface, borderBottom: `1px solid ${theme.border}`,
        flexShrink: 0,
      }}>
        <span style={{ fontSize: theme.fsMd }}>🔧</span>
        <span style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary }}>Skills</span>
        {selectedSkills.length > 0 && (
          <span style={{
            fontSize: theme.fsXs, fontWeight: 700,
            background: `${theme.accent}22`, border: `1px solid ${theme.accent}55`,
            color: theme.accent, borderRadius: 99, padding: '2px 8px',
          }}>已选 {selectedSkills.length}</span>
        )}

        {/* Tab pills */}
        <div style={{ display: 'flex', gap: 4, marginLeft: 'auto' }}>
          {[['list', '📚 选择'], ['build', '✨ 构建']].map(([t, label]) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              style={{
                padding: '4px 12px', borderRadius: 99, cursor: 'pointer',
                fontSize: theme.fsSm, fontWeight: 700, fontFamily: 'inherit',
                border: `1.5px solid ${tab === t ? SK.amber : theme.border}`,
                background: tab === t ? SK.amberBg : 'none',
                color: tab === t ? SK.amber : theme.textMuted,
                transition: 'all 0.14s',
              }}
            >{label}</button>
          ))}
        </div>

        <button onClick={onClose} style={{
          background: 'none', border: 'none', cursor: 'pointer',
          fontSize: theme.fsLg, color: theme.textMuted,
          width: 26, height: 26, borderRadius: 6,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }}>×</button>
      </div>

      {/* ── Body ──────────────────────────────────────────────────────────── */}
      <div style={{ flex: 1, overflowY: 'auto' }}>

        {tab === 'list' && (
          <div style={{ padding: '12px 14px 14px' }}>
            {newSkill && (
              <div style={{
                marginBottom: 10, padding: '7px 12px', borderRadius: 8,
                background: theme.successBg, border: `1px solid ${theme.successBorder}`,
                fontSize: theme.fsSm, color: theme.success, fontWeight: 600,
              }}>
                ✓ 新 Skill <strong>{newSkill}</strong> 已添加并自动选中
              </div>
            )}
            <SkillListTab
              selectedSkills={selectedSkills}
              onToggle={onToggle}
              refreshKey={refreshKey}
            />
          </div>
        )}

        {tab === 'build' && (
          <SkillBuilder
            onSkillSaved={handleSkillSaved}
            onClose={onClose}
          />
        )}
      </div>
    </div>
  );
}
