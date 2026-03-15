/**
 * InputBar — Redesigned with SVG icons, segmented mode control,
 * cleaner layout and modern action buttons.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { theme }        from '../theme';
import { MODES, MODE_BY_ID } from '../constants/modes';
import { SkillPicker }  from './SkillPicker';
import { getModeContent } from '../i18n';

const EXT_ICON = {
  '.pdf':'PDF', '.doc':'DOC', '.docx':'DOC', '.xls':'XLS', '.xlsx':'XLS',
  '.csv':'CSV', '.txt':'TXT', '.md':'MD', '.py':'PY', '.js':'JS',
  '.ts':'TS', '.json':'JSON', '.zip':'ZIP',
};
function extLabel(name) {
  const ext = name.slice(name.lastIndexOf('.')).toLowerCase();
  return EXT_ICON[ext] || 'FILE';
}

// ─── SVG Icons ────────────────────────────────────────────────────────────────
const Ic = {
  paperclip: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <path d="M13 6.5L7 12.5a4 4 0 01-5.66-5.66l6.37-6.37a2.5 2.5 0 013.54 3.54L5.2 10.08a1 1 0 01-1.41-1.41L9.5 3" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  image: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <rect x="1.5" y="1.5" width="12" height="12" rx="2" stroke="currentColor" strokeWidth="1.4"/>
      <circle cx="5.5" cy="5.5" r="1.5" stroke="currentColor" strokeWidth="1.2"/>
      <path d="M1.5 10l3.5-3 3 3 2-2 3 3" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  bolt: (
    <svg width="15" height="15" viewBox="0 0 15 15" fill="none">
      <path d="M9 1L3 9h5l-2 5 6-8H7L9 1z" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  send: (
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
      <path d="M12.5 7L1.5 1.5l2.5 5.5-2.5 5.5L12.5 7z" fill="currentColor"/>
    </svg>
  ),
  clear: (
    <svg width="13" height="13" viewBox="0 0 13 13" fill="none">
      <path d="M2 2l9 9M11 2l-9 9" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/>
    </svg>
  ),
  stop: (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <rect x="2" y="2" width="8" height="8" rx="1.5" fill="currentColor"/>
    </svg>
  ),
};

// ─── File picker popup ────────────────────────────────────────────────────────
function FilePicker({ attachedFiles, onToggle, onClose }) {
  const [uploads, setUploads] = useState([]);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    fetch('/api/uploads').then(r => r.json()).then(d => setUploads(d.files || [])).finally(() => setLoading(false));
  }, []);

  return (
    <div style={{
      position: 'absolute', bottom: 'calc(100% + 8px)', left: 0, right: 0,
      background: theme.bgSurface, border: `1px solid ${theme.border}`,
      borderRadius: theme.rMd, boxShadow: theme.shadowLg, zIndex: 100,
      maxHeight: 260, display: 'flex', flexDirection: 'column', overflow: 'hidden',
    }}>
      <div style={{
        padding: '10px 14px', borderBottom: `1px solid ${theme.border}`,
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
      }}>
        <span style={{ fontSize: theme.fsSm, fontWeight: 600, color: theme.textSecondary }}>
          附加上传文件
        </span>
        <button onClick={onClose} style={{
          background: 'none', border: 'none', color: theme.textMuted,
          cursor: 'pointer', display: 'flex', padding: 3, borderRadius: theme.rSm,
        }}>{Ic.clear}</button>
      </div>
      <div style={{ overflowY: 'auto', padding: '6px' }}>
        {loading
          ? <div style={{ padding: 20, textAlign: 'center', color: theme.textMuted, fontSize: theme.fsSm }}>加载中…</div>
          : uploads.length === 0
          ? <div style={{ padding: 20, textAlign: 'center', color: theme.textMuted, fontSize: theme.fsSm }}>暂无上传文件</div>
          : uploads.map(f => {
              const checked = attachedFiles.includes(f.name);
              return (
                <div key={f.name} onClick={() => onToggle(f.name)} style={{
                  display: 'flex', alignItems: 'center', gap: 9,
                  padding: '7px 9px', borderRadius: theme.r, cursor: 'pointer',
                  background: checked ? theme.bgActive : 'transparent',
                  transition: theme.transition,
                }}>
                  <div style={{
                    width: 30, height: 30, borderRadius: theme.rSm, flexShrink: 0,
                    background: checked ? theme.accentDim : theme.bgElevated,
                    border: `1px solid ${checked ? theme.borderAccent : theme.border}`,
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    fontSize: 9.5, fontWeight: 700,
                    color: checked ? theme.accent : theme.textMuted,
                    fontFamily: theme.fontMono,
                  }}>{extLabel(f.name)}</div>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: theme.fsSm, color: theme.textSecondary, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{f.name}</div>
                    <div style={{ fontSize: theme.fsXs, color: theme.textMuted }}>{(f.size / 1024).toFixed(0)} KB</div>
                  </div>
                  {checked && (
                    <div style={{
                      width: 18, height: 18, borderRadius: '50%',
                      background: theme.accent, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0,
                    }}>
                      <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
                        <path d="M2 5l2 2 4-4" stroke="white" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
                      </svg>
                    </div>
                  )}
                </div>
              );
            })
        }
      </div>
    </div>
  );
}

// ─── Mode Tabs — segmented pill control ──────────────────────────────────────
function ModeTabs({ uiMode, onChange, disabled }) {
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 2,
      background: theme.bgElevated,
      border: `1px solid ${theme.border}`,
      borderRadius: theme.rMd, padding: 3,
    }}>
      {MODES.map(m => {
        const active = uiMode === m.id;
        return (
          <button key={m.id} onClick={() => !disabled && onChange(m.id)} disabled={disabled}
            title={m.hint}
            style={{
              padding: '4px 10px', borderRadius: theme.r,
              border: 'none',
              background: active
                ? theme.bgSurface
                : 'transparent',
              color: active ? theme.textPrimary : theme.textMuted,
              fontSize: theme.fsSm, fontWeight: active ? 600 : 400,
              cursor: disabled ? 'not-allowed' : 'pointer',
              opacity: disabled ? 0.5 : 1,
              transition: theme.transition,
              fontFamily: 'inherit',
              whiteSpace: 'nowrap',
              boxShadow: active ? theme.shadow : 'none',
              display: 'flex', alignItems: 'center', gap: 5,
            }}
            onMouseEnter={e => { if (!active && !disabled) e.currentTarget.style.color = theme.textSecondary; }}
            onMouseLeave={e => { if (!active) e.currentTarget.style.color = theme.textMuted; }}
          >
            <span style={{ fontSize: 12, opacity: active ? 1 : 0.6 }}>{m.icon}</span>
            {m.label}
          </button>
        );
      })}
    </div>
  );
}

// ─── Icon action button ───────────────────────────────────────────────────────
function ActionBtn({ onClick, title, children, active, badge }) {
  const [hov, setHov] = useState(false);
  return (
    <button onClick={onClick} title={title}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        background: active
          ? theme.accentDim
          : hov ? theme.bgElevated : 'transparent',
        border: `1px solid ${active ? theme.borderAccent : hov ? theme.border : 'transparent'}`,
        borderRadius: theme.r, padding: '5px 8px',
        cursor: 'pointer', color: active ? theme.accent : hov ? theme.textSecondary : theme.textMuted,
        display: 'inline-flex', alignItems: 'center', gap: 4,
        transition: theme.transition, position: 'relative',
        fontSize: theme.fsSm,
      }}>
      {children}
      {badge > 0 && (
        <span style={{
          minWidth: 14, height: 14, borderRadius: 99,
          background: theme.accent, color: '#fff',
          fontSize: 9, fontWeight: 700,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          padding: '0 3px',
        }}>{badge}</span>
      )}
    </button>
  );
}

// ─── Main InputBar ────────────────────────────────────────────────────────────
export function InputBar({
  value, onChange,
  attachedFiles = [], onToggleFile, onClearFiles,
  onSend, onAnswer,
  selectedSkills = [], onToggleSkill, onClearSkills,
  onResetChat, disabled, llmStatus, mode,
  uiMode, onUiModeChange,
  lang = 'zh',
  tokenStats = null,
  boostActive = false,
  onToggleBoost,
}) {
  const textareaRef      = useRef(null);
  const fileInputRef     = useRef(null);
  const [focused, setFocused]             = useState(false);
  const [skillsOpen, setSkillsOpen]       = useState(false);
  const [filePickerOpen, setFilePickerOpen] = useState(false);
  const [images, setImages]               = useState([]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 180) + 'px';
  }, [value]);

  useEffect(() => { if (selectedSkills.length > 0) textareaRef.current?.focus(); }, [selectedSkills.length]);
  useEffect(() => { if (mode !== 'chat') setImages([]); }, [mode]);
  useEffect(() => { setSkillsOpen(false); setFilePickerOpen(false); }, [mode]);

  const addImageFromFile = useCallback(file => {
    if (!file?.type.startsWith('image/')) return;
    const r = new FileReader();
    r.onload = e => setImages(p => [...p, { dataUrl: e.target.result, mime: file.type, name: file.name || 'image' }]);
    r.readAsDataURL(file);
  }, []);

  const handlePaste = useCallback(e => {
    if (mode !== 'chat') return;
    for (const item of (e.clipboardData?.items || [])) {
      if (item.type.startsWith('image/')) { e.preventDefault(); addImageFromFile(item.getAsFile()); break; }
    }
  }, [mode, addImageFromFile]);

  const handleDrop = useCallback(e => {
    if (mode !== 'chat') return;
    e.preventDefault();
    Array.from(e.dataTransfer?.files || []).forEach(addImageFromFile);
  }, [mode, addImageFromFile]);

  const isAwaiting = llmStatus?.phase === 'awaiting_answer';
  const canSend = isAwaiting
    ? value.trim().length > 0
    : !disabled && (value.trim().length > 0 || images.length > 0 || attachedFiles.length > 0);

  const hasChips = selectedSkills.length > 0 || images.length > 0 || attachedFiles.length > 0 || boostActive;

  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(); }
    if (e.key === 'Escape') { setSkillsOpen(false); setFilePickerOpen(false); }
  }

  function submit() {
    if (isAwaiting && onAnswer) {
      const v = value.trim(); if (!v) return;
      onAnswer(v); onChange(''); return;
    }
    if (!canSend || disabled) return;
    const imgs = images.map(img => ({ data: img.dataUrl.split(',')[1] || '', mime: img.mime }));
    onSend(value, imgs, selectedSkills, attachedFiles);
    setImages([]);
    setFilePickerOpen(false);
  }

  const placeholder = isAwaiting
    ? (lang === 'en' ? '💬 Type your answer and press Enter…' : '💬 输入回答，按 Enter 提交…')
    : (getModeContent(uiMode, lang)?.placeholder || MODE_BY_ID[uiMode]?.placeholder || (lang === 'en' ? 'Describe your task…' : '描述您的任务…'));

  return (
    <div style={{
      padding: '8px 20px 14px',
      borderTop: `1px solid ${isAwaiting ? theme.accent + '66' : theme.border}`,
      background: theme.bg, flexShrink: 0,
    }}
      onDrop={handleDrop}
      onDragOver={e => e.preventDefault()}>

      <div style={{ maxWidth: 800, margin: '0 auto', position: 'relative' }}>

        {/* Awaiting-answer banner */}
        {isAwaiting && (
          <div style={{
            marginBottom: 8, padding: '7px 12px', borderRadius: theme.r,
            background: theme.accent + '14', border: `1px solid ${theme.accent}44`,
            color: theme.accent, fontSize: theme.fsSm, fontWeight: 600,
            display: 'flex', alignItems: 'center', gap: 6,
          }}>
            <span>💬</span>
            <span>{lang === 'en'
              ? 'Agent waiting for your answer — type below and press Enter'
              : 'Agent 等待您的回复 — 在下方输入并按 Enter'}</span>
          </div>
        )}

        {/* Mode tabs row + reset */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8, gap: 10 }}>
          <ModeTabs uiMode={uiMode} onChange={onUiModeChange} disabled={disabled} />
          {mode === 'chat' && (
            <button onClick={onResetChat}
              style={{
                background: 'none', border: 'none', cursor: 'pointer',
                fontSize: theme.fsSm, color: theme.textMuted,
                fontFamily: 'inherit', padding: '3px 8px',
                borderRadius: theme.rSm, transition: theme.transition,
                display: 'flex', alignItems: 'center', gap: 5,
              }}
              onMouseEnter={e => { e.currentTarget.style.color = theme.textSecondary; e.currentTarget.style.background = theme.bgHover; }}
              onMouseLeave={e => { e.currentTarget.style.color = theme.textMuted; e.currentTarget.style.background = 'none'; }}>
              {Ic.clear}
              {lang === 'en' ? 'Clear' : '清除历史'}
            </button>
          )}
        </div>

        {/* Popups */}
        {skillsOpen     && <SkillPicker selectedSkills={selectedSkills} onToggle={onToggleSkill} onClose={() => setSkillsOpen(false)} />}
        {filePickerOpen && <FilePicker attachedFiles={attachedFiles} onToggle={onToggleFile} onClose={() => setFilePickerOpen(false)} />}

        {/* Chip strip */}
        {hasChips && (
          <div style={{ display: 'flex', gap: 5, marginBottom: 7, flexWrap: 'wrap', alignItems: 'center' }}>
            {/* Boost active indicator chip */}
            {boostActive && (
              <span
                onClick={onToggleBoost}
                title={lang === 'zh' ? '点击关闭 Agent 增强' : 'Click to disable Agent Boost'}
                style={{
                  display: 'inline-flex', alignItems: 'center', gap: 4,
                  padding: '2px 8px', borderRadius: 99,
                  background: theme.accentDim, border: `1px solid ${theme.accentBorder}`,
                  color: theme.accent, fontSize: theme.fsXs, fontWeight: 700,
                  cursor: 'pointer', letterSpacing: '0.02em',
                  boxShadow: `0 0 6px ${theme.accent}25`,
                  userSelect: 'none',
                }}>
                <span style={{ fontSize: 10 }}>⚡</span>
                {lang === 'zh' ? 'Agent 增强' : 'Boost'}
                <span style={{ marginLeft: 2, opacity: 0.6, fontSize: 10 }}>✕</span>
              </span>
            )}
            {selectedSkills.map(name => (
              <Chip key={name} onRemove={() => onToggleSkill(name)} color={theme.accent}>
                {Ic.bolt} {name}
              </Chip>
            ))}
            {attachedFiles.map(name => (
              <Chip key={name} onRemove={() => onToggleFile(name)}>
                <span style={{ fontFamily: theme.fontMono, fontSize: 10, fontWeight: 700 }}>{extLabel(name)}</span>
                {name}
              </Chip>
            ))}
            {images.map((img, i) => (
              <Chip key={i} onRemove={() => setImages(p => p.filter((_, j) => j !== i))}>
                <img src={img.dataUrl} alt="" style={{ width: 14, height: 14, borderRadius: 2, objectFit: 'cover' }} />
                {img.name}
              </Chip>
            ))}
          </div>
        )}

        {/* Main text box */}
        <div style={{
          border: `1.5px solid ${focused ? theme.borderFocus : theme.border}`,
          borderRadius: theme.rLg,
          background: theme.bgSurface,
          overflow: 'hidden', transition: theme.transition,
          boxShadow: focused ? `0 0 0 3px ${theme.accent}12` : theme.shadow,
        }}>
          <textarea
            ref={textareaRef}
            value={value}
            onChange={e => onChange(e.target.value)}
            onKeyDown={handleKeyDown}
            onPaste={handlePaste}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            placeholder={placeholder}
            disabled={isAwaiting ? false : disabled}
            rows={1}
            style={{
              width: '100%', padding: '12px 16px',
              background: 'transparent', border: 'none', outline: 'none',
              color: theme.textPrimary, fontSize: theme.fsMd, lineHeight: 1.6,
              resize: 'none', fontFamily: 'inherit',
              display: 'block', minHeight: 46, maxHeight: 180,
              caretColor: theme.accent,
            }}
          />

          {/* Bottom toolbar */}
          <div style={{
            padding: '5px 8px 7px', display: 'flex', alignItems: 'center', gap: 3,
            borderTop: `1px solid ${theme.borderLight}`,
          }}>
            {/* Left: action buttons */}
            <div style={{ display: 'flex', gap: 2, flex: 1, alignItems: 'center' }}>
              <ActionBtn
                title="附加文件" active={filePickerOpen || attachedFiles.length > 0}
                badge={attachedFiles.length}
                onClick={() => { setFilePickerOpen(p => !p); setSkillsOpen(false); }}>
                {Ic.paperclip}
              </ActionBtn>
              {mode === 'chat' && (
                <>
                  <ActionBtn title="插入图片" active={images.length > 0} badge={images.length}
                    onClick={() => fileInputRef.current?.click()}>
                    {Ic.image}
                  </ActionBtn>
                  <input ref={fileInputRef} type="file" accept="image/*" multiple style={{ display: 'none' }}
                    onChange={e => Array.from(e.target.files || []).forEach(addImageFromFile)} />
                </>
              )}
              {mode !== 'chat' && (
                <ActionBtn title="选择 Skills" active={skillsOpen || selectedSkills.length > 0} badge={selectedSkills.length}
                  onClick={() => { setSkillsOpen(p => !p); setFilePickerOpen(false); }}>
                  {Ic.bolt}
                </ActionBtn>
              )}
              {/* ⚡ Boost button — agent/swarm/skill modes only */}
              {mode !== 'chat' && onToggleBoost && (
                <button
                  onClick={onToggleBoost}
                  title={boostActive
                    ? (lang === 'zh' ? '⚡ Agent 增强已开启 · 点击关闭' : '⚡ Agent Boost ON · click to disable')
                    : (lang === 'zh' ? '⚡ 开启 Agent 增强 Skill — 提升所有 Agent 的规划、执行与可靠性' : '⚡ Enable Agent Booster Skill — enhances planning, execution & reliability for all agents')}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 4,
                    padding: '4px 9px', borderRadius: theme.r,
                    border: `1px solid ${boostActive ? theme.accentBorder : theme.border}`,
                    background: boostActive ? theme.accentDim : 'transparent',
                    color: boostActive ? theme.accent : theme.textMuted,
                    cursor: 'pointer', fontSize: theme.fsXs, fontWeight: boostActive ? 700 : 400,
                    fontFamily: 'inherit', transition: theme.transition,
                    boxShadow: boostActive ? `0 0 8px ${theme.accent}30` : 'none',
                    position: 'relative',
                  }}
                  onMouseEnter={e => {
                    if (!boostActive) {
                      e.currentTarget.style.borderColor = theme.accentBorder;
                      e.currentTarget.style.color = theme.accent;
                      e.currentTarget.style.background = theme.accentDim + '80';
                    }
                  }}
                  onMouseLeave={e => {
                    if (!boostActive) {
                      e.currentTarget.style.borderColor = theme.border;
                      e.currentTarget.style.color = theme.textMuted;
                      e.currentTarget.style.background = 'transparent';
                    }
                  }}
                >
                  <span style={{
                    fontSize: 11,
                    filter: boostActive ? 'drop-shadow(0 0 3px currentColor)' : 'none',
                    transition: 'filter 0.2s',
                  }}>⚡</span>
                  <span style={{ letterSpacing: '0.02em' }}>
                    {boostActive
                      ? (lang === 'zh' ? 'Boost 开' : 'Boost ON')
                      : 'Boost'}
                  </span>
                  {boostActive && (
                    <span style={{
                      position: 'absolute', top: -3, right: -3,
                      width: 6, height: 6, borderRadius: '50%',
                      background: theme.accent,
                      boxShadow: `0 0 4px ${theme.accent}`,
                      animation: 'pulse 2s ease infinite',
                    }} />
                  )}
                </button>
              )}
            </div>

            {/* Right: hint + send */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ fontSize: 10.5, color: theme.textMuted }}>
                {lang === 'en' ? '⏎ Send · ⇧⏎ Newline' : '⏎ 发送 · ⇧⏎ 换行'}
              </span>
              <button
                onClick={submit}
                disabled={!canSend}
                style={{
                  padding: '6px 14px', borderRadius: theme.r,
                  background: canSend
                    ? `linear-gradient(135deg, ${theme.accent}, ${theme.accentHover})`
                    : theme.bgElevated,
                  border: `1px solid ${canSend ? 'transparent' : theme.border}`,
                  color: canSend ? '#fff' : theme.textMuted,
                  fontSize: theme.fsSm, fontWeight: 600,
                  cursor: canSend ? 'pointer' : 'not-allowed',
                  fontFamily: 'inherit',
                  display: 'flex', alignItems: 'center', gap: 6,
                  transition: theme.transition,
                  boxShadow: canSend ? `0 2px 8px ${theme.accent}40` : 'none',
                }}
                onMouseEnter={e => { if (canSend) e.currentTarget.style.boxShadow = `0 4px 14px ${theme.accent}50`; }}
                onMouseLeave={e => { if (canSend) e.currentTarget.style.boxShadow = `0 2px 8px ${theme.accent}40`; }}>
                {Ic.send}
                {lang === 'en' ? 'Send' : '发送'}
              </button>
            </div>
          </div>
        </div>

        {/* Token stats row */}
        {tokenStats && (
          <div style={{ marginTop: 5, display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 5 }}>
            <TokenPill label="↑" value={tokenStats.input} color={theme.info} title={lang === 'en' ? 'Input tokens' : '输入 Token'} />
            <TokenPill label="↓" value={tokenStats.output} color={theme.success} title={lang === 'en' ? 'Output tokens' : '输出 Token'} />
            <TokenPill label="Σ" value={tokenStats.total} color={theme.accent} title={lang === 'en' ? 'Total tokens' : '总 Token'} highlight />
            {tokenStats.task_dir && <span title={tokenStats.task_dir} style={{ fontSize: 11, color: theme.textMuted, cursor: 'default' }}>📁</span>}
          </div>
        )}
      </div>
    </div>
  );
}

function Chip({ children, onRemove, color }) {
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: 4,
      padding: '3px 8px', borderRadius: 99,
      background: color ? `${color}12` : theme.bgSurface,
      border: `1px solid ${color ? `${color}28` : theme.border}`,
      color: color || theme.textSecondary,
      fontSize: theme.fsSm, fontWeight: 500, maxWidth: 180,
    }}>
      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>{children}</span>
      <button onClick={onRemove} style={{
        background: 'none', border: 'none', padding: 0, cursor: 'pointer',
        color: 'inherit', opacity: 0.5, fontSize: 13, lineHeight: 1,
        display: 'flex', alignItems: 'center', flexShrink: 0,
      }}>×</button>
    </span>
  );
}

function TokenPill({ label, value, color, title, highlight }) {
  return (
    <span title={title} style={{
      padding: '1px 7px', borderRadius: 99,
      background: highlight ? `${color}12` : theme.bgElevated,
      border: `1px solid ${highlight ? `${color}28` : theme.borderLight}`,
      fontSize: 10.5, color: highlight ? color : theme.textMuted,
      display: 'inline-flex', alignItems: 'center', gap: 3,
      fontFamily: theme.fontMono, fontWeight: highlight ? 600 : 400,
    }}>
      <span style={{ color, fontWeight: 700 }}>{label}</span>
      {value?.toLocaleString()}
    </span>
  );
}
