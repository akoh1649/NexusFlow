/**
 * SkillBuilder — Generate a new Skill from uploaded file or pasted text.
 *
 * Flow:
 *  1. User drops a file OR pastes long text
 *  2. "Generate Skill" → POST /api/skills/generate  (LLM builds SKILL.md)
 *  3. Preview panel: editable name, description, full instructions
 *  4. "Add to Project" → POST /api/skills  (saves to skills/<name>/SKILL.md)
 *  5. Success → refreshes SkillPicker list, highlights new skill
 *
 * File handling:
 *  - Text/code/JSON/MD/CSV/YAML: read as UTF-8, send raw content
 *  - PDF/DOCX/binary: backend extracts via tools/extract.py via multipart upload
 *    (the /api/skills/generate endpoint receives the file bytes directly)
 */
import { useCallback, useRef, useState } from 'react';
import { api } from '../api';
import { theme } from '../theme';

// ── Palette (mirrors SkillGraph amber theme) ──────────────────────────────────
const SK = {
  amber:       '#b05d0f',
  amberBg:     'rgba(176,93,15,0.09)',
  amberBorder: 'rgba(176,93,15,0.28)',
  amberHover:  'rgba(176,93,15,0.16)',
  terra:       '#9a3412',
  terraBg:     'rgba(154,52,18,0.08)',
  violet:      '#6d28d9',
  violetBg:    'rgba(109,40,217,0.08)',
};

// Text file extensions we can read client-side
const TEXT_EXTS = new Set([
  'txt','md','rst','log','py','js','ts','jsx','tsx','java','c','cpp','h','cs',
  'go','rb','php','swift','kt','rs','r','sql','sh','bat','ps1',
  'json','yaml','yml','toml','ini','cfg','conf','env','html','htm','css','xml','csv',
]);

// Binary types — send metadata + file bytes to backend for extraction
const BINARY_EXTS = new Set(['pdf','docx','doc','xlsx','xls','pptx','ppt']);

const ACCEPTED = [...TEXT_EXTS, ...BINARY_EXTS].map(e => `.${e}`).join(',');

const MAX_TEXT_CHARS = 80_000;

// ── File extraction via backend (PDF / DOCX etc.) ─────────────────────────────
async function extractFileContent(file) {
  const ext = file.name.split('.').pop().toLowerCase();

  if (TEXT_EXTS.has(ext)) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload  = e => resolve(e.target.result || '');
      r.onerror = () => reject(new Error('Failed to read file'));
      r.readAsText(file, 'utf-8');
    });
  }

  if (BINARY_EXTS.has(ext)) {
    // Send the raw file bytes to the dedicated backend endpoint
    // which uses tools/extract.py to get actual text content
    const fd = new FormData();
    fd.append('file', file);
    const res = await fetch('/api/skills/generate-from-file', { method: 'POST', body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `Upload failed (${res.status})`);
    }
    return { fromFile: true, result: await res.json() };
  }

  throw new Error(`Unsupported file type: .${ext}`);
}

// ── Dots loading animation ────────────────────────────────────────────────────
function Dots() {
  return (
    <span style={{ display: 'inline-flex', gap: 3, alignItems: 'center' }}>
      {[0, 1, 2].map(i => (
        <span key={i} style={{
          width: 5, height: 5, borderRadius: '50%', background: SK.amber,
          animation: `skBuildDot 1.2s ease-in-out ${i * 0.2}s infinite`,
          display: 'inline-block',
        }} />
      ))}
    </span>
  );
}

// ── Drop zone / file input ────────────────────────────────────────────────────
function DropZone({ onFile, disabled }) {
  const [drag, setDrag] = useState(false);
  const inputRef = useRef(null);

  const handleDrop = useCallback((e) => {
    e.preventDefault();
    setDrag(false);
    const file = e.dataTransfer.files[0];
    if (file) onFile(file);
  }, [onFile]);

  const handleDragOver = (e) => { e.preventDefault(); setDrag(true); };
  const handleDragLeave = () => setDrag(false);

  return (
    <div
      onClick={() => !disabled && inputRef.current?.click()}
      onDrop={handleDrop}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      style={{
        border: `2px dashed ${drag ? SK.amber : theme.border}`,
        borderRadius: 12,
        padding: '24px 20px',
        textAlign: 'center',
        cursor: disabled ? 'default' : 'pointer',
        background: drag ? SK.amberBg : theme.bgSurface,
        transition: 'all 0.15s',
        opacity: disabled ? 0.55 : 1,
      }}
    >
      <div style={{ fontSize: 28, marginBottom: 8 }}>📄</div>
      <div style={{ fontSize: theme.fsMd, fontWeight: 600, color: theme.textSecondary, marginBottom: 4 }}>
        拖拽文件到此处，或点击选择
      </div>
      <div style={{ fontSize: theme.fsXs, color: theme.textMuted, lineHeight: 1.6 }}>
        支持：TXT · MD · PDF · DOCX · CSV · JSON · YAML · PY · JS · HTML · 等
      </div>
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED}
        style={{ display: 'none' }}
        onChange={e => { const f = e.target.files[0]; if (f) onFile(f); e.target.value = ''; }}
      />
    </div>
  );
}

// ── Editable field ────────────────────────────────────────────────────────────
function Field({ label, value, onChange, mono, rows, maxLength, hint, error }) {
  const isTextarea = rows > 1;
  return (
    <div style={{ marginBottom: 14 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, marginBottom: 4 }}>
        <label style={{ fontSize: theme.fsXs, fontWeight: 700, color: theme.textMuted,
          letterSpacing: '0.06em', textTransform: 'uppercase' }}>{label}</label>
        {hint && <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>{hint}</span>}
        {maxLength && (
          <span style={{ marginLeft: 'auto', fontSize: theme.fsXs,
            color: value.length > maxLength * 0.9 ? theme.danger : theme.textMuted }}>
            {value.length}/{maxLength}
          </span>
        )}
      </div>
      {isTextarea ? (
        <textarea
          value={value}
          onChange={e => onChange(e.target.value)}
          rows={rows}
          style={{
            width: '100%', boxSizing: 'border-box',
            padding: '8px 10px', borderRadius: 8,
            border: `1px solid ${error ? theme.danger : theme.border}`,
            background: theme.bgInput, color: theme.textPrimary,
            fontSize: theme.fsSm, fontFamily: mono ? theme.fontMono : theme.fontSans,
            lineHeight: 1.55, resize: 'vertical', outline: 'none',
            transition: 'border-color 0.15s',
          }}
          onFocus={e => { e.target.style.borderColor = SK.amber; }}
          onBlur={e => { e.target.style.borderColor = error ? theme.danger : theme.border; }}
        />
      ) : (
        <input
          type="text"
          value={value}
          onChange={e => onChange(e.target.value)}
          style={{
            width: '100%', boxSizing: 'border-box',
            padding: '7px 10px', borderRadius: 8,
            border: `1px solid ${error ? theme.danger : theme.border}`,
            background: theme.bgInput, color: theme.textPrimary,
            fontSize: theme.fsSm, fontFamily: mono ? theme.fontMono : theme.fontSans,
            outline: 'none', transition: 'border-color 0.15s',
          }}
          onFocus={e => { e.target.style.borderColor = SK.amber; }}
          onBlur={e => { e.target.style.borderColor = error ? theme.danger : theme.border; }}
        />
      )}
      {error && <div style={{ fontSize: theme.fsXs, color: theme.danger, marginTop: 3 }}>{error}</div>}
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────
export function SkillBuilder({ onSkillSaved, onClose }) {
  // ── Input state ────────────────────────────────────────────────────────────
  const [inputMode, setInputMode]   = useState('file');  // 'file' | 'text'
  const [rawText,   setRawText]     = useState('');
  const [fileName,  setFileName]    = useState('');
  const [fileInfo,  setFileInfo]    = useState(null);    // {name, size, type}
  const fileRef = useRef(null);                           // real File object for retry

  // ── Generation state ───────────────────────────────────────────────────────
  const [genStatus,  setGenStatus]  = useState('idle'); // 'idle'|'reading'|'generating'|'done'|'error'
  const [genError,   setGenError]   = useState('');

  // ── Preview / edit state ───────────────────────────────────────────────────
  const [skillName,  setSkillName]  = useState('');
  const [skillDesc,  setSkillDesc]  = useState('');
  const [skillInstr, setSkillInstr] = useState('');
  const [nameError,  setNameError]  = useState('');

  // ── Save state ─────────────────────────────────────────────────────────────
  const [saveStatus, setSaveStatus] = useState('idle'); // 'idle'|'saving'|'saved'|'error'
  const [saveError,  setSaveError]  = useState('');
  const [overwrite,  setOverwrite]  = useState(false);

  const nameOk = /^[a-z0-9\-]+$/.test(skillName) && skillName.length > 0;

  // ── Sanitise name as user types ────────────────────────────────────────────
  const handleNameChange = (v) => {
    const sanitised = v.toLowerCase().replace(/[\s_]+/g, '-').replace(/[^a-z0-9\-]/g, '').replace(/-+/g, '-').slice(0, 64);
    setSkillName(sanitised);
    setNameError(sanitised && !/^[a-z0-9\-]+$/.test(sanitised) ? '只允许小写字母、数字和连字符' : '');
    setSaveStatus('idle');
  };

  // ── File selected ──────────────────────────────────────────────────────────
  const handleFile = useCallback(async (file) => {
    fileRef.current = file;
    setFileInfo({ name: file.name, size: file.size });
    setFileName(file.name);
    setGenStatus('idle');
    setGenError('');
    setSkillName('');
    setSkillDesc('');
    setSkillInstr('');
    setSaveStatus('idle');

    // Auto-generate immediately on file pick
    await runGenerate(file, null);
  }, []); // eslint-disable-line

  // ── Generate skill ─────────────────────────────────────────────────────────
  const runGenerate = useCallback(async (file, text) => {
    setGenStatus('reading');
    setGenError('');
    setSkillName('');
    setSkillDesc('');
    setSkillInstr('');
    setSaveStatus('idle');

    try {
      let content, fname, prebuilt = null;

      if (file) {
        setGenStatus('reading');
        const result = await extractFileContent(file);
        // Binary files return a pre-built result from the backend directly
        if (result && result.fromFile) {
          prebuilt = result.result;
        } else {
          content = typeof result === 'object' ? result.text : result;
        }
        fname = file.name;
      } else {
        content = (text || rawText).trim();
        fname   = fileName || '';
        if (!content) { setGenError('请输入文本内容'); setGenStatus('error'); return; }
      }

      if (content && content.length > MAX_TEXT_CHARS) {
        content = content.slice(0, MAX_TEXT_CHARS) + '\n\n[... truncated ...]';
      }

      setGenStatus('generating');

      const result = prebuilt || await api.skills.generate(content, fname);

      setSkillName(result.name || '');
      setSkillDesc(result.description || '');
      setSkillInstr(result.instructions || '');
      setGenStatus('done');
    } catch (err) {
      setGenError(err.message || '生成失败，请重试');
      setGenStatus('error');
    }
  }, [rawText, fileName]);

  // ── Save skill ─────────────────────────────────────────────────────────────
  const handleSave = useCallback(async () => {
    if (!nameOk || !skillDesc || !skillInstr) return;
    setSaveStatus('saving');
    setSaveError('');
    try {
      await api.skills.save({
        name:         skillName,
        description:  skillDesc.slice(0, 200),
        instructions: skillInstr,
        overwrite,
      });
      setSaveStatus('saved');
      if (onSkillSaved) onSkillSaved(skillName);
    } catch (err) {
      // 409 = already exists
      if (err.message.includes('409') || err.message.includes('already exists')) {
        setSaveError(`Skill "${skillName}" 已存在`);
        setOverwrite(true);
      } else {
        setSaveError(err.message || '保存失败');
      }
      setSaveStatus('error');
    }
  }, [skillName, skillDesc, skillInstr, overwrite, nameOk, onSkillSaved]);

  const isGenerating = genStatus === 'reading' || genStatus === 'generating';
  const hasDraft = genStatus === 'done' || (genStatus === 'error' && skillName);

  return (
    <div style={{ fontFamily: theme.fontSans }}>
      <style>{`
        @keyframes skBuildDot {
          0%,100% { opacity: 0.25; transform: scale(0.85); }
          50%      { opacity: 1;    transform: scale(1.15); }
        }
        @keyframes skBuildSlide {
          from { opacity: 0; transform: translateY(8px); }
          to   { opacity: 1; transform: translateY(0); }
        }
      `}</style>

      {/* ── Input panel ───────────────────────────────────────────────────── */}
      <div style={{ padding: '14px 16px', borderBottom: `1px solid ${theme.border}` }}>

        {/* Tab toggle */}
        <div style={{ display: 'flex', gap: 6, marginBottom: 14 }}>
          {[['file', '📄 上传文件'], ['text', '📝 粘贴文本']].map(([mode, label]) => (
            <button
              key={mode}
              onClick={() => { setInputMode(mode); setGenStatus('idle'); setGenError(''); }}
              style={{
                padding: '5px 14px', borderRadius: 99, cursor: 'pointer',
                fontSize: theme.fsSm, fontWeight: 600, fontFamily: 'inherit',
                border: `1.5px solid ${inputMode === mode ? SK.amber : theme.border}`,
                background: inputMode === mode ? SK.amberBg : theme.bgSurface,
                color: inputMode === mode ? SK.amber : theme.textMuted,
                transition: 'all 0.14s',
              }}
            >{label}</button>
          ))}
        </div>

        {inputMode === 'file' ? (
          <>
            <DropZone onFile={handleFile} disabled={isGenerating} />
            {fileInfo && (
              <div style={{
                marginTop: 8, padding: '6px 10px', borderRadius: 8,
                background: theme.bgSurface, border: `1px solid ${theme.border}`,
                display: 'flex', alignItems: 'center', gap: 8, fontSize: theme.fsXs,
              }}>
                <span style={{ fontSize: theme.fsMd }}>📎</span>
                <span style={{ color: theme.textSecondary, fontWeight: 600 }}>{fileInfo.name}</span>
                <span style={{ color: theme.textMuted }}>
                  {(fileInfo.size / 1024).toFixed(1)} KB
                </span>
                {!isGenerating && genStatus !== 'done' && (
                  <button
                    onClick={() => fileRef.current && handleFile(fileRef.current)}
                    style={{
                      marginLeft: 'auto', background: 'none', border: 'none',
                      color: SK.amber, cursor: 'pointer', fontSize: theme.fsXs, fontWeight: 700,
                    }}
                  >重新生成</button>
                )}
              </div>
            )}
          </>
        ) : (
          <>
            <Field
              label="文本内容"
              value={rawText}
              onChange={setRawText}
              rows={8}
              hint="粘贴文档、说明书、工作流描述等任何文本"
            />
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <input
                type="text"
                placeholder="来源文件名（可选，帮助 AI 理解类型）"
                value={fileName}
                onChange={e => setFileName(e.target.value)}
                style={{
                  flex: 1, padding: '7px 10px', borderRadius: 8,
                  border: `1px solid ${theme.border}`, background: theme.bgInput,
                  color: theme.textSecondary, fontSize: theme.fsSm, fontFamily: 'inherit', outline: 'none',
                }}
              />
              <button
                onClick={() => runGenerate(null, rawText)}
                disabled={isGenerating || !rawText.trim()}
                style={{
                  padding: '7px 18px', borderRadius: 8, cursor: isGenerating ? 'default' : 'pointer',
                  border: 'none', fontFamily: 'inherit', fontWeight: 700, fontSize: theme.fsSm,
                  background: isGenerating || !rawText.trim() ? theme.bgElevated : SK.amber,
                  color:      isGenerating || !rawText.trim() ? theme.textMuted  : '#fff',
                  transition: 'all 0.15s',
                  display: 'flex', alignItems: 'center', gap: 8,
                }}
              >
                {isGenerating ? <><Dots /> 生成中…</> : '✨ 生成 Skill'}
              </button>
            </div>
          </>
        )}

        {/* Status bar */}
        {isGenerating && (
          <div style={{
            marginTop: 10, padding: '8px 12px', borderRadius: 8,
            background: SK.amberBg, border: `1px solid ${SK.amberBorder}`,
            display: 'flex', alignItems: 'center', gap: 10,
            fontSize: theme.fsSm, color: SK.amber, fontWeight: 600,
          }}>
            <Dots />
            {genStatus === 'reading' ? '正在提取文件内容…' : '✨ AI 正在分析内容并生成 Skill…'}
          </div>
        )}
        {genStatus === 'error' && (
          <div style={{
            marginTop: 10, padding: '8px 12px', borderRadius: 8,
            background: theme.dangerBg, border: `1px solid ${theme.dangerBorder}`,
            fontSize: theme.fsSm, color: theme.danger,
          }}>
            ✗ {genError}
            <button
              onClick={() => inputMode === 'file'
                ? handleFile({ name: fileInfo?.name, size: fileInfo?.size })
                : runGenerate(null, rawText)
              }
              style={{
                marginLeft: 10, background: 'none', border: 'none',
                color: theme.danger, cursor: 'pointer', fontWeight: 700, fontSize: theme.fsXs,
                textDecoration: 'underline',
              }}
            >重试</button>
          </div>
        )}
      </div>

      {/* ── Preview / Edit panel ───────────────────────────────────────────── */}
      {hasDraft && (
        <div style={{ padding: '14px 16px', animation: 'skBuildSlide 0.22s ease' }}>

          {/* Section label */}
          <div style={{
            display: 'flex', alignItems: 'center', gap: 8, marginBottom: 14,
            paddingBottom: 10, borderBottom: `1px solid ${theme.border}`,
          }}>
            <span style={{ fontSize: theme.fsMd }}>✨</span>
            <span style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary }}>
              Skill 预览 — 可直接编辑
            </span>
            <span style={{
              marginLeft: 'auto', fontSize: theme.fsXs, padding: '2px 8px', borderRadius: 99,
              background: SK.amberBg, color: SK.amber, border: `1px solid ${SK.amberBorder}`,
              fontWeight: 700,
            }}>草稿</span>
          </div>

          {/* Skill name */}
          <Field
            label="Skill 名称"
            value={skillName}
            onChange={handleNameChange}
            mono
            hint="仅小写字母、数字、连字符"
            maxLength={64}
            error={nameError}
          />

          {/* Description */}
          <Field
            label="描述"
            value={skillDesc}
            onChange={v => { setSkillDesc(v); setSaveStatus('idle'); }}
            maxLength={200}
            hint="一句话描述"
          />

          {/* Instructions */}
          <Field
            label="完整指令"
            value={skillInstr}
            onChange={v => { setSkillInstr(v); setSaveStatus('idle'); }}
            rows={14}
            mono
            hint="Markdown 格式，包含工作流、规则和示例"
          />

          {/* Generated SKILL.md preview (collapsible) */}
          <SkillMdPreview name={skillName} desc={skillDesc} instructions={skillInstr} />

          {/* Overwrite checkbox — shown after 409 */}
          {overwrite && (
            <div style={{
              marginBottom: 12, padding: '8px 12px', borderRadius: 8,
              background: 'rgba(176,93,15,0.06)', border: `1px solid ${SK.amberBorder}`,
              display: 'flex', alignItems: 'center', gap: 8,
            }}>
              <input
                type="checkbox" id="sk-overwrite"
                checked={overwrite} onChange={e => setOverwrite(e.target.checked)}
              />
              <label htmlFor="sk-overwrite" style={{ fontSize: theme.fsSm, color: SK.amber, fontWeight: 600, cursor: 'pointer' }}>
                覆盖已存在的同名 Skill
              </label>
            </div>
          )}

          {/* Save button */}
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <button
              onClick={handleSave}
              disabled={saveStatus === 'saving' || saveStatus === 'saved' || !nameOk || !skillDesc}
              style={{
                flex: 1, padding: '9px 18px', borderRadius: 10,
                border: 'none', cursor: (saveStatus === 'saving' || !nameOk || !skillDesc) ? 'default' : 'pointer',
                fontFamily: 'inherit', fontWeight: 700, fontSize: theme.fsMd,
                background:
                  saveStatus === 'saved'  ? theme.success :
                  saveStatus === 'saving' ? theme.bgElevated :
                  (!nameOk || !skillDesc) ? theme.bgElevated :
                  `linear-gradient(135deg, ${SK.amber}, ${SK.terra})`,
                color:
                  saveStatus === 'saved'  ? '#fff' :
                  saveStatus === 'saving' ? theme.textMuted :
                  (!nameOk || !skillDesc) ? theme.textMuted : '#fff',
                boxShadow: saveStatus === 'saved' ? 'none' : (!nameOk || !skillDesc) ? 'none' : `0 2px 12px ${SK.amber}44`,
                transition: 'all 0.2s',
                display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
              }}
            >
              {saveStatus === 'saving' ? <><Dots /> 保存中…</> :
               saveStatus === 'saved'  ? '✓ 已添加到项目' :
               '⚡ 添加到项目'}
            </button>

            {saveStatus !== 'saved' && (
              <button
                onClick={() => { setGenStatus('idle'); setSkillName(''); setSkillDesc(''); setSkillInstr(''); setFileInfo(null); setRawText(''); setFileName(''); setSaveStatus('idle'); setOverwrite(false); fileRef.current = null; }}
                style={{
                  padding: '9px 14px', borderRadius: 10,
                  border: `1px solid ${theme.border}`, background: 'none',
                  color: theme.textMuted, cursor: 'pointer', fontFamily: 'inherit',
                  fontSize: theme.fsSm, fontWeight: 600,
                }}
              >重置</button>
            )}
          </div>

          {saveError && (
            <div style={{
              marginTop: 8, padding: '7px 10px', borderRadius: 8,
              background: theme.dangerBg, border: `1px solid ${theme.dangerBorder}`,
              fontSize: theme.fsSm, color: theme.danger,
            }}>✗ {saveError}</div>
          )}

          {saveStatus === 'saved' && (
            <div style={{
              marginTop: 10, padding: '10px 14px', borderRadius: 10,
              background: theme.successBg, border: `1px solid ${theme.successBorder}`,
              fontSize: theme.fsSm, color: theme.success, fontWeight: 600,
              animation: 'skBuildSlide 0.2s ease',
            }}>
              ✓ Skill <strong>{skillName}</strong> 已成功添加到项目，可在 Skill 列表中选用。
              <button
                onClick={onClose}
                style={{
                  marginLeft: 10, background: 'none', border: 'none',
                  color: theme.success, cursor: 'pointer', fontWeight: 700,
                  fontSize: theme.fsXs, textDecoration: 'underline',
                }}
              >关闭</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ── SKILL.md formatted preview (collapsible) ──────────────────────────────────
function SkillMdPreview({ name, desc, instructions }) {
  const [open, setOpen] = useState(false);

  const skillMd = `---\nname: ${name || 'skill-name'}\ndescription: ${desc || '...'}\n---\n\n${instructions}`;

  return (
    <div style={{
      marginBottom: 14, borderRadius: 8,
      border: `1px solid ${theme.border}`,
      overflow: 'hidden',
    }}>
      <button
        onClick={() => setOpen(o => !o)}
        style={{
          width: '100%', padding: '7px 12px', background: theme.bgSurface,
          border: 'none', cursor: 'pointer', fontFamily: 'inherit',
          display: 'flex', alignItems: 'center', gap: 8,
          borderBottom: open ? `1px solid ${theme.border}` : 'none',
        }}
      >
        <span style={{ fontSize: theme.fsXs, fontWeight: 700, color: theme.textMuted,
          letterSpacing: '0.07em', textTransform: 'uppercase' }}>📋 SKILL.md 预览</span>
        <span style={{ marginLeft: 'auto', fontSize: theme.fsXs, color: theme.textMuted }}>{open ? '▲' : '▼'}</span>
      </button>

      {open && (
        <pre style={{
          margin: 0, padding: '10px 12px',
          fontSize: '11px', fontFamily: theme.fontMono,
          color: theme.textSecondary, lineHeight: 1.6,
          background: theme.bgElevated,
          maxHeight: 300, overflowY: 'auto', whiteSpace: 'pre-wrap', wordBreak: 'break-word',
        }}>{skillMd}</pre>
      )}
    </div>
  );
}
