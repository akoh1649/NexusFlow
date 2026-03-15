/**
 * FileUploadPanel v3 — Redesigned.
 * Clean modal with segmented tabs, SVG icons, polished file rows.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { theme } from '../theme';

// ─── Utilities ────────────────────────────────────────────────────────────────
const EXT_META = {
  '.py':   { label:'Python', color:'#d97706' },
  '.js':   { label:'JS',     color:'#ca8a04' },
  '.jsx':  { label:'JSX',    color:'#ca8a04' },
  '.ts':   { label:'TS',     color:'#2563eb' },
  '.tsx':  { label:'TSX',    color:'#2563eb' },
  '.json': { label:'JSON',   color:'#7c3aed' },
  '.csv':  { label:'CSV',    color:'#16a34a' },
  '.xlsx': { label:'Excel',  color:'#15803d' },
  '.xls':  { label:'Excel',  color:'#15803d' },
  '.pdf':  { label:'PDF',    color:'#dc2626' },
  '.docx': { label:'Word',   color:'#2563eb' },
  '.doc':  { label:'Word',   color:'#2563eb' },
  '.txt':  { label:'TXT',    color:'#64748b' },
  '.md':   { label:'MD',     color:'#0891b2' },
  '.png':  { label:'Image',  color:'#ec4899' },
  '.jpg':  { label:'Image',  color:'#ec4899' },
  '.jpeg': { label:'Image',  color:'#ec4899' },
  '.gif':  { label:'Image',  color:'#ec4899' },
  '.html': { label:'HTML',   color:'#ea580c' },
  '.zip':  { label:'ZIP',    color:'#78716c' },
  '.sh':   { label:'Shell',  color:'#0f766e' },
  '.yaml': { label:'YAML',   color:'#4338ca' },
  '.yml':  { label:'YAML',   color:'#4338ca' },
};

function getExtMeta(name = '') {
  const ext = name.slice(name.lastIndexOf('.')).toLowerCase();
  return EXT_META[ext] || { label: ext.replace('.', '').toUpperCase() || 'FILE', color: '#64748b' };
}

function fmtSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1048576).toFixed(2)} MB`;
}

// ─── SVG Icons ────────────────────────────────────────────────────────────────
const Ic = {
  upload: (
    <svg width="32" height="32" viewBox="0 0 32 32" fill="none">
      <path d="M16 22V10M10 16l6-6 6 6M8 26h16" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  folder: (
    <svg width="32" height="32" viewBox="0 0 32 32" fill="none">
      <path d="M4 10a2 2 0 012-2h7.17a2 2 0 011.41.58l1.84 1.84H26a2 2 0 012 2v12a2 2 0 01-2 2H6a2 2 0 01-2-2V10z" stroke="currentColor" strokeWidth="2"/>
    </svg>
  ),
  attach: (
    <svg width="13" height="13" viewBox="0 0 13 13" fill="none">
      <path d="M11 5.5L6 10.5a3.5 3.5 0 01-4.95-4.95L6.6 0.95a2 2 0 012.83 2.83L4.5 8.7a.75.75 0 01-1.06-1.06L8.5 2.5" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  download: (
    <svg width="13" height="13" viewBox="0 0 13 13" fill="none">
      <path d="M6.5 1v8M3.5 6.5l3 3 3-3M2 11h9" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  trash: (
    <svg width="13" height="13" viewBox="0 0 13 13" fill="none">
      <path d="M2 3.5h9M5 3.5v-1h3v1M4 3.5l.5 7h4l.5-7" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  ),
  close: (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
      <path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"/>
    </svg>
  ),
  link: (
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
      <path d="M6 8a3 3 0 004.24.47l2-2a3 3 0 00-4.24-4.24l-1.1 1.1" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round"/>
      <path d="M8 6a3 3 0 00-4.24-.47l-2 2a3 3 0 004.24 4.24l1.1-1.1" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round"/>
    </svg>
  ),
};

// ─── File row ─────────────────────────────────────────────────────────────────
function FileRow({ file, onDelete, onQuickAttach }) {
  const [hov, setHov] = useState(false);
  const meta = getExtMeta(file.name);

  return (
    <div
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      style={{
        display: 'flex', alignItems: 'center', gap: 10,
        padding: '8px 10px', borderRadius: theme.r,
        background: hov ? theme.bgHover : 'transparent',
        transition: theme.transition,
      }}>

      {/* Type badge block */}
      <div style={{
        width: 36, height: 36, borderRadius: theme.rSm, flexShrink: 0,
        background: `${meta.color}12`,
        border: `1px solid ${meta.color}28`,
        display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
        gap: 1,
      }}>
        <span style={{
          fontSize: 9, fontWeight: 800, color: meta.color,
          fontFamily: theme.fontMono, letterSpacing: '0.02em',
        }}>{meta.label}</span>
      </div>

      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{
          fontSize: theme.fsSm, fontWeight: 500, color: theme.textPrimary,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
        }}>{file.name}</div>
        <div style={{ fontSize: 10.5, color: theme.textMuted, marginTop: 1 }}>
          {fmtSize(file.size)}
        </div>
      </div>

      {/* Action buttons (visible on hover) */}
      <div style={{
        display: 'flex', gap: 3, alignItems: 'center',
        opacity: hov ? 1 : 0, transition: 'opacity 0.12s',
      }}>
        {onQuickAttach && (
          <ActionBtn title="附加到消息" color={theme.accent} onClick={() => onQuickAttach(file.name)}>
            {Ic.attach}
          </ActionBtn>
        )}
        <a
          href={`/api/toolspace/download?path=${encodeURIComponent(file.path)}`}
          download={file.name}
          style={{
            width: 28, height: 28, borderRadius: theme.rSm,
            border: `1px solid ${theme.border}`,
            background: 'transparent',
            color: theme.textMuted, cursor: 'pointer',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            textDecoration: 'none', transition: theme.transition,
          }}
          onMouseEnter={e => { e.currentTarget.style.borderColor = theme.borderStrong; e.currentTarget.style.color = theme.textSecondary; }}
          onMouseLeave={e => { e.currentTarget.style.borderColor = theme.border; e.currentTarget.style.color = theme.textMuted; }}
          title="下载"
        >
          {Ic.download}
        </a>
        <ActionBtn title="删除" danger onClick={() => onDelete(file.name)}>
          {Ic.trash}
        </ActionBtn>
      </div>
    </div>
  );
}

function ActionBtn({ onClick, title, children, color, danger }) {
  const [hov, setHov] = useState(false);
  const c = danger ? theme.danger : (color || theme.textMuted);
  return (
    <button onClick={onClick} title={title}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        width: 28, height: 28, borderRadius: theme.rSm,
        border: `1px solid ${hov ? (danger ? theme.dangerBorder : theme.border) : theme.border}`,
        background: hov ? (danger ? theme.dangerBg : theme.bgElevated) : 'transparent',
        color: hov ? c : theme.textMuted,
        cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
        transition: theme.transition,
      }}>
      {children}
    </button>
  );
}

// ─── Drop zone ────────────────────────────────────────────────────────────────
function DropZone({ uploading, dragging, onDragOver, onDragLeave, onDrop, onClick }) {
  return (
    <div
      onDrop={onDrop}
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onClick={onClick}
      style={{
        margin: '14px 14px 8px',
        borderRadius: theme.rMd,
        border: `2px dashed ${dragging ? theme.accent : theme.border}`,
        background: dragging ? `${theme.accent}08` : theme.bgSurface,
        padding: '28px 20px',
        display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8,
        cursor: 'pointer', transition: 'all 0.15s',
        color: dragging ? theme.accent : theme.textMuted,
      }}>
      <div style={{ opacity: dragging ? 1 : 0.5, transition: 'opacity 0.15s' }}>
        {uploading
          ? <div style={{ width: 32, height: 32, borderRadius: '50%', border: `3px solid ${theme.border}`, borderTopColor: theme.accent, animation: 'spin 0.8s linear infinite' }} />
          : Ic.upload
        }
      </div>
      <div style={{ fontSize: theme.fsMd, fontWeight: 600, color: dragging ? theme.accent : theme.textSecondary }}>
        {uploading ? '正在上传…' : dragging ? '释放以上传' : '拖拽文件到这里，或点击选择'}
      </div>
      <div style={{ fontSize: theme.fsSm, color: theme.textMuted }}>
        PDF · Excel · CSV · 代码 · 图片 · 任意格式
      </div>
      {!uploading && (
        <div style={{
          marginTop: 4, padding: '5px 16px', borderRadius: theme.r,
          border: `1px solid ${theme.borderAccent}`,
          background: theme.accentDim,
          fontSize: theme.fsSm, fontWeight: 600, color: theme.accent,
        }}>
          选择文件
        </div>
      )}
    </div>
  );
}

// ─── Upload progress strip ────────────────────────────────────────────────────
function ProgressStrip({ items }) {
  if (!items.length) return null;
  return (
    <div style={{ padding: '0 14px 8px' }}>
      {items.map((p, i) => (
        <div key={i} style={{
          display: 'flex', alignItems: 'center', gap: 8,
          padding: '5px 10px', borderRadius: theme.r, marginBottom: 3,
          background: p.error ? theme.dangerBg : p.done ? theme.successBg : `${theme.accent}09`,
          border: `1px solid ${p.error ? theme.dangerBorder : p.done ? theme.successBorder : `${theme.accent}28`}`,
          fontSize: theme.fsSm,
        }}>
          {p.error
            ? <svg width="12" height="12" viewBox="0 0 12 12" fill="none"><path d="M2 2l8 8M10 2l-8 8" stroke={theme.danger} strokeWidth="1.5" strokeLinecap="round"/></svg>
            : p.done
            ? <svg width="12" height="12" viewBox="0 0 12 12" fill="none"><path d="M2 6l3 3 5-5" stroke={theme.success} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
            : <div style={{ width: 12, height: 12, borderRadius: '50%', border: `2px solid ${theme.border}`, borderTopColor: theme.accent, animation: 'spin 0.8s linear infinite' }} />
          }
          <span style={{ flex: 1, color: theme.textSecondary, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {p.name}
          </span>
          {p.error && <span style={{ color: theme.danger, fontSize: theme.fsXs }}>失败</span>}
          {p.done  && <span style={{ color: theme.success, fontSize: theme.fsXs }}>完成</span>}
        </div>
      ))}
    </div>
  );
}

// ─── Folder tab ───────────────────────────────────────────────────────────────
function FolderTab({ onFolderMounted }) {
  const [folderPath,  setFolderPath]  = useState('');
  const [alias,       setAlias]       = useState('');
  const [mounting,    setMounting]    = useState(false);
  const [result,      setResult]      = useState(null);
  const [folders,     setFolders]     = useState([]);
  const [loadingList, setLoadingList] = useState(true);
  const [unmounting,  setUnmounting]  = useState(null);
  // Browse-upload state
  const [uploadResult, setUploadResult] = useState(null);
  const [uploading,    setUploading]    = useState(false);
  const [uploadProg,   setUploadProg]   = useState([]);
  const folderPickerRef = useRef(null);
  const filePickerRef   = useRef(null);

  const loadFolders = useCallback(() => {
    setLoadingList(true);
    fetch('/api/uploads/folders')
      .then(r => r.json()).then(d => setFolders(d.folders || []))
      .catch(() => {}).finally(() => setLoadingList(false));
  }, []);
  useEffect(() => { loadFolders(); }, [loadFolders]);

  const mount = async () => {
    if (!folderPath.trim()) return;
    setMounting(true); setResult(null);
    try {
      const r = await fetch('/api/uploads/mount-folder', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ folder_path: folderPath.trim(), alias: alias.trim() }),
      });
      const d = await r.json();
      if (r.ok && d.ok) {
        setResult({ ok: true, msg: `已挂载 ${d.files_linked} 个文件 → ${d.folder_name}` });
        setFolderPath(''); setAlias(''); loadFolders();
        if (onFolderMounted) onFolderMounted(d.folder_name);
      } else {
        setResult({ ok: false, msg: d.detail || d.error || '挂载失败' });
      }
    } catch (e) { setResult({ ok: false, msg: e.message }); }
    setMounting(false);
  };

  const unmount = async (name) => {
    if (!window.confirm(`卸载文件夹 "${name}"？（不会删除原始文件）`)) return;
    setUnmounting(name);
    try {
      await fetch(`/api/uploads/folders/${encodeURIComponent(name)}`, { method: 'DELETE' });
      loadFolders();
    } catch (e) { alert('卸载失败: ' + e.message); }
    setUnmounting(null);
  };

  // Upload files selected via browser picker (folder or individual files)
  const handleBrowseUpload = useCallback(async (fileList) => {
    if (!fileList?.length) return;
    setUploading(true); setUploadResult(null);
    const items = Array.from(fileList);
    setUploadProg(items.map(f => ({ name: f.name, done: false, error: null })));
    const fd = new FormData();
    items.forEach(f => fd.append('files', f));
    try {
      const res = await fetch('/api/upload', { method: 'POST', body: fd });
      if (res.ok) {
        setUploadProg(items.map(f => ({ name: f.name, done: true, error: null })));
        setUploadResult({ ok: true, msg: `已上传 ${items.length} 个文件到工作区` });
        setTimeout(() => { setUploadProg([]); setUploadResult(null); }, 3000);
      } else {
        const txt = await res.text();
        setUploadProg(items.map(f => ({ name: f.name, done: false, error: txt })));
        setUploadResult({ ok: false, msg: txt || '上传失败' });
      }
    } catch (e) {
      setUploadResult({ ok: false, msg: e.message });
    } finally { setUploading(false); }
  }, []);

  const iStyle = {
    width: '100%', padding: '8px 11px', borderRadius: theme.r,
    border: `1px solid ${theme.border}`, background: theme.bgInput,
    color: theme.textPrimary, fontSize: theme.fsSm, outline: 'none',
    boxSizing: 'border-box', fontFamily: 'inherit', transition: theme.transition,
  };

  return (
    <div style={{ padding: '14px 16px' }}>

      {/* ── Section 1: Browse & Upload from local machine ──────────────── */}
      <div style={{
        background: theme.bgSurface, border: `1px solid ${theme.border}`,
        borderRadius: theme.rMd, padding: '16px', marginBottom: 14,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 9, marginBottom: 12 }}>
          <div style={{
            width: 32, height: 32, borderRadius: theme.rSm,
            background: theme.successBg, border: `1px solid ${theme.successBorder}`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontSize: 15,
          }}>📂</div>
          <div>
            <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary }}>浏览并上传文件</div>
            <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 1 }}>
              从本地选择文件夹或文件直接上传到工作区
            </div>
          </div>
        </div>

        {/* Hidden file inputs */}
        <input
          ref={folderPickerRef} type="file" style={{ display: 'none' }}
          // @ts-ignore — webkitdirectory is a non-standard but widely supported attr
          webkitdirectory="true" multiple
          onChange={e => { handleBrowseUpload(e.target.files); e.target.value = ''; }}
        />
        <input
          ref={filePickerRef} type="file" style={{ display: 'none' }}
          multiple
          onChange={e => { handleBrowseUpload(e.target.files); e.target.value = ''; }}
        />

        {/* Picker buttons */}
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            onClick={() => folderPickerRef.current?.click()}
            disabled={uploading}
            style={{
              flex: 1, minWidth: 140, padding: '8px 14px', borderRadius: theme.r,
              border: `1px solid ${theme.border}`,
              background: uploading ? theme.bgElevated : theme.bgSurface,
              color: uploading ? theme.textMuted : theme.textSecondary,
              fontSize: theme.fsSm, fontWeight: 600, cursor: uploading ? 'not-allowed' : 'pointer',
              fontFamily: 'inherit', display: 'flex', alignItems: 'center', justifyContent: 'center',
              gap: 6, transition: theme.transition,
            }}
            onMouseEnter={e => { if (!uploading) { e.currentTarget.style.borderColor = theme.accent; e.currentTarget.style.color = theme.accent; } }}
            onMouseLeave={e => { e.currentTarget.style.borderColor = theme.border; e.currentTarget.style.color = theme.textSecondary; }}
          >
            🗂 选择文件夹
          </button>
          <button
            onClick={() => filePickerRef.current?.click()}
            disabled={uploading}
            style={{
              flex: 1, minWidth: 140, padding: '8px 14px', borderRadius: theme.r,
              border: `1px solid ${theme.border}`,
              background: uploading ? theme.bgElevated : theme.bgSurface,
              color: uploading ? theme.textMuted : theme.textSecondary,
              fontSize: theme.fsSm, fontWeight: 600, cursor: uploading ? 'not-allowed' : 'pointer',
              fontFamily: 'inherit', display: 'flex', alignItems: 'center', justifyContent: 'center',
              gap: 6, transition: theme.transition,
            }}
            onMouseEnter={e => { if (!uploading) { e.currentTarget.style.borderColor = theme.accent; e.currentTarget.style.color = theme.accent; } }}
            onMouseLeave={e => { e.currentTarget.style.borderColor = theme.border; e.currentTarget.style.color = theme.textSecondary; }}
          >
            📄 选择文件
          </button>
        </div>

        {/* Upload progress pills */}
        {uploadProg.length > 0 && (
          <div style={{ marginTop: 10, display: 'flex', flexWrap: 'wrap', gap: 5 }}>
            {uploadProg.slice(0, 8).map((p, i) => (
              <span key={i} style={{
                fontSize: theme.fsXs, padding: '2px 8px', borderRadius: 99,
                background: p.error ? theme.dangerBg : p.done ? theme.successBg : theme.bgElevated,
                border: `1px solid ${p.error ? theme.dangerBorder : p.done ? theme.successBorder : theme.border}`,
                color: p.error ? theme.danger : p.done ? theme.success : theme.textMuted,
                maxWidth: 160, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
              }}>
                {p.done ? '✓' : p.error ? '✗' : '…'} {p.name}
              </span>
            ))}
            {uploadProg.length > 8 && (
              <span style={{ fontSize: theme.fsXs, color: theme.textMuted }}>
                +{uploadProg.length - 8} 个文件
              </span>
            )}
          </div>
        )}

        {/* Upload result */}
        {uploadResult && (
          <div style={{
            marginTop: 10, padding: '7px 11px', borderRadius: theme.r,
            background: uploadResult.ok ? theme.successBg : theme.dangerBg,
            border: `1px solid ${uploadResult.ok ? theme.successBorder : theme.dangerBorder}`,
            fontSize: theme.fsSm, color: uploadResult.ok ? theme.success : theme.danger,
            display: 'flex', alignItems: 'center', gap: 6,
          }}>
            {uploadResult.ok ? '✓' : '✗'} {uploadResult.msg}
          </div>
        )}
      </div>

      {/* ── Section 2: Mount by server path ────────────────────────────── */}
      <div style={{
        background: theme.bgSurface, border: `1px solid ${theme.border}`,
        borderRadius: theme.rMd, padding: '16px', marginBottom: 16,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 9, marginBottom: 10 }}>
          <div style={{
            width: 32, height: 32, borderRadius: theme.rSm,
            background: theme.accentDim, border: `1px solid ${theme.borderAccent}`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: theme.accent,
          }}>{Ic.link}</div>
          <div>
            <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary }}>挂载服务器路径</div>
            <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 1 }}>
              将服务器上已有路径链接到工作区，无需复制
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div>
            <label style={{ fontSize: theme.fsXs, fontWeight: 600, color: theme.textMuted, display: 'block', marginBottom: 4, letterSpacing: '0.04em', textTransform: 'uppercase' }}>
              服务器文件夹路径 *
            </label>
            <input
              value={folderPath} onChange={e => setFolderPath(e.target.value)}
              placeholder="/Users/you/data  或  C:\Users\you\data"
              style={iStyle}
              onFocus={e => { e.target.style.borderColor = theme.borderFocus; e.target.style.boxShadow = `0 0 0 2px ${theme.accent}18`; }}
              onBlur={e => { e.target.style.borderColor = theme.border; e.target.style.boxShadow = 'none'; }}
              onKeyDown={e => e.key === 'Enter' && mount()}
            />
          </div>
          <div>
            <label style={{ fontSize: theme.fsXs, fontWeight: 600, color: theme.textMuted, display: 'block', marginBottom: 4, letterSpacing: '0.04em', textTransform: 'uppercase' }}>
              显示别名（可选）
            </label>
            <input
              value={alias} onChange={e => setAlias(e.target.value)}
              placeholder="my-data-folder"
              style={iStyle}
              onFocus={e => { e.target.style.borderColor = theme.borderFocus; e.target.style.boxShadow = `0 0 0 2px ${theme.accent}18`; }}
              onBlur={e => { e.target.style.borderColor = theme.border; e.target.style.boxShadow = 'none'; }}
            />
          </div>
        </div>

        <button
          onClick={mount} disabled={mounting || !folderPath.trim()}
          style={{
            marginTop: 12, padding: '7px 18px', borderRadius: theme.r,
            border: 'none',
            background: mounting || !folderPath.trim()
              ? theme.bgElevated
              : `linear-gradient(135deg, ${theme.accent}, ${theme.accentHover})`,
            color: mounting || !folderPath.trim() ? theme.textMuted : '#fff',
            fontSize: theme.fsSm, fontWeight: 600, cursor: mounting || !folderPath.trim() ? 'not-allowed' : 'pointer',
            fontFamily: 'inherit', display: 'flex', alignItems: 'center', gap: 7,
            transition: theme.transition,
          }}>
          {Ic.link}
          {mounting ? '挂载中…' : '挂载路径'}
        </button>

        {result && (
          <div style={{
            marginTop: 10, padding: '7px 11px', borderRadius: theme.r,
            background: result.ok ? theme.successBg : theme.dangerBg,
            border: `1px solid ${result.ok ? theme.successBorder : theme.dangerBorder}`,
            fontSize: theme.fsSm, color: result.ok ? theme.success : theme.danger,
            display: 'flex', alignItems: 'center', gap: 6,
          }}>
            {result.ok ? '✓' : '✗'} {result.msg}
          </div>
        )}
      </div>

      {/* Mounted folders list */}
      <div style={{ fontSize: 10, fontWeight: 700, color: theme.textMuted, marginBottom: 8, letterSpacing: '0.08em', textTransform: 'uppercase', fontFamily: theme.fontMono }}>
        已挂载 ({folders.length})
      </div>

      {loadingList ? (
        <div style={{ color: theme.textMuted, fontSize: theme.fsSm, padding: '16px', textAlign: 'center' }}>加载中…</div>
      ) : folders.length === 0 ? (
        <div style={{ padding: '20px', textAlign: 'center', color: theme.textMuted, fontSize: theme.fsSm }}>
          <div style={{ fontSize: 28, opacity: 0.25, marginBottom: 6 }}>📂</div>
          尚未挂载任何文件夹
        </div>
      ) : folders.map(f => (
        <div key={f.folder_dir} style={{
          background: theme.bgSurface, border: `1px solid ${theme.border}`,
          borderRadius: theme.r, padding: '10px 13px', marginBottom: 7,
          display: 'flex', alignItems: 'center', gap: 10,
        }}>
          <div style={{
            width: 34, height: 34, borderRadius: theme.rSm, flexShrink: 0,
            background: theme.bgElevated, border: `1px solid ${theme.border}`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: theme.textMuted,
          }}>{Ic.folder}</div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: theme.fsSm, fontWeight: 600, color: theme.textPrimary }}>
              {f.alias || f.folder_dir}
            </div>
            <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 2 }}>
              {f.source_path} · {f.current_files} 个文件
            </div>
          </div>
          <button
            onClick={() => unmount(f.folder_dir)} disabled={unmounting === f.folder_dir}
            style={{
              padding: '4px 10px', borderRadius: theme.r,
              border: `1px solid ${theme.dangerBorder}`,
              background: theme.dangerBg, color: theme.danger,
              cursor: 'pointer', fontSize: theme.fsXs, fontWeight: 600,
              fontFamily: 'inherit', flexShrink: 0,
            }}>
            {unmounting === f.folder_dir ? '…' : '卸载'}
          </button>
        </div>
      ))}

      <div style={{
        marginTop: 12, padding: '9px 12px', borderRadius: theme.r,
        background: theme.infoBg, border: `1px solid rgba(3,105,161,0.18)`,
        fontSize: theme.fsXs, color: theme.info, lineHeight: 1.6,
      }}>
        🔒 系统目录（/etc、/sys、~/.ssh 等）无法挂载。仅挂载顶层文件，不递归子目录。
      </div>
    </div>
  );
}

// ─── Main FileUploadPanel ─────────────────────────────────────────────────────
export function FileUploadPanel({ open, onClose, onQuickAttach }) {
  const [tab,       setTab]      = useState('upload');
  const [files,     setFiles]    = useState([]);
  const [dragging,  setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [progress,  setProgress] = useState([]);
  const fileInputRef = useRef(null);

  const fetchFiles = useCallback(() => {
    fetch('/api/uploads').then(r => r.json()).then(d => setFiles(d.files || [])).catch(() => {});
  }, []);

  useEffect(() => { if (open) fetchFiles(); }, [open, fetchFiles]);

  const uploadFiles = useCallback(async (fileList) => {
    if (!fileList?.length) return;
    setUploading(true);
    const items = Array.from(fileList);
    setProgress(items.map(f => ({ name: f.name, done: false, error: null })));
    const fd = new FormData();
    items.forEach(f => fd.append('files', f));
    try {
      const res = await fetch('/api/upload', { method: 'POST', body: fd });
      if (res.ok) {
        setProgress(items.map(f => ({ name: f.name, done: true, error: null })));
        fetchFiles();
        setTimeout(() => setProgress([]), 2500);
      } else {
        const txt = await res.text();
        setProgress(items.map(f => ({ name: f.name, done: false, error: txt })));
      }
    } catch (e) {
      setProgress(items.map(f => ({ name: f.name, done: false, error: e.message })));
    } finally { setUploading(false); }
  }, [fetchFiles]);

  const handleDrop = useCallback((e) => {
    e.preventDefault(); setDragging(false);
    uploadFiles(e.dataTransfer.files);
  }, [uploadFiles]);

  const handleDelete = useCallback(async (name) => {
    if (!window.confirm(`删除文件 "${name}"？`)) return;
    await fetch(`/api/uploads/${encodeURIComponent(name)}`, { method: 'DELETE' });
    fetchFiles();
  }, [fetchFiles]);

  if (!open) return null;

  return (
    <div
      style={{
        position: 'fixed', inset: 0, zIndex: 200,
        background: theme.bgOverlay, backdropFilter: 'blur(4px)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}
      onClick={onClose}>

      <div
        onClick={e => e.stopPropagation()}
        style={{
          width: 560, maxHeight: '86vh',
          background: theme.bg, borderRadius: theme.rXl,
          border: `1px solid ${theme.border}`,
          boxShadow: theme.shadowXl,
          display: 'flex', flexDirection: 'column', overflow: 'hidden',
          animation: 'fadeIn 0.16s ease',
        }}>

        {/* Header */}
        <div style={{
          padding: '14px 18px', borderBottom: `1px solid ${theme.border}`,
          display: 'flex', alignItems: 'center', gap: 10, flexShrink: 0,
          background: theme.bgSurface,
        }}>
          <div style={{
            width: 32, height: 32, borderRadius: theme.rSm, flexShrink: 0,
            background: theme.accentDim, border: `1px solid ${theme.borderAccent}`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: theme.accent, fontSize: 15,
          }}>📁</div>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: theme.fsMd, fontWeight: 700, color: theme.textPrimary }}>文件管理</div>
            <div style={{ fontSize: theme.fsXs, color: theme.textMuted, marginTop: 1 }}>
              上传文件或挂载本地目录供 Agent 使用
            </div>
          </div>
          <button
            onClick={onClose}
            style={{
              width: 28, height: 28, borderRadius: theme.r,
              border: `1px solid ${theme.border}`,
              background: 'transparent', color: theme.textMuted,
              cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
              transition: theme.transition,
            }}
            onMouseEnter={e => { e.currentTarget.style.background = theme.bgHover; e.currentTarget.style.color = theme.textPrimary; }}
            onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; e.currentTarget.style.color = theme.textMuted; }}>
            {Ic.close}
          </button>
        </div>

        {/* Segmented tab control */}
        <div style={{
          padding: '8px 14px', borderBottom: `1px solid ${theme.border}`,
          flexShrink: 0, background: theme.bgSurface,
          display: 'flex', alignItems: 'center', gap: 8,
        }}>
          <div style={{
            display: 'flex', background: theme.bgElevated,
            border: `1px solid ${theme.border}`,
            borderRadius: theme.rMd, padding: 3, gap: 2,
          }}>
            {[
              { id: 'upload', label: '文件上传', icon: '☁️' },
              { id: 'folder', label: '本地文件夹', icon: '🗂' },
            ].map(t => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                style={{
                  padding: '5px 14px', borderRadius: theme.r,
                  border: 'none', cursor: 'pointer',
                  background: tab === t.id ? theme.bgSurface : 'transparent',
                  boxShadow: tab === t.id ? theme.shadow : 'none',
                  color: tab === t.id ? theme.textPrimary : theme.textMuted,
                  fontSize: theme.fsSm, fontWeight: tab === t.id ? 600 : 400,
                  fontFamily: 'inherit', transition: theme.transition,
                  display: 'flex', alignItems: 'center', gap: 5,
                }}>
                <span>{t.icon}</span>
                {t.label}
              </button>
            ))}
          </div>
          {tab === 'upload' && (
            <span style={{ fontSize: theme.fsXs, color: theme.textMuted, marginLeft: 'auto' }}>
              {files.length} 个文件
            </span>
          )}
        </div>

        {/* Content */}
        <div style={{ flex: 1, overflowY: 'auto' }}>
          {tab === 'upload' && (
            <div>
              <DropZone
                uploading={uploading} dragging={dragging}
                onDragOver={e => { e.preventDefault(); setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
              />
              <input
                ref={fileInputRef} type="file" multiple style={{ display: 'none' }}
                onChange={e => { uploadFiles(e.target.files); e.target.value = ''; }}
              />

              <ProgressStrip items={progress} />

              {/* File list */}
              <div style={{ borderTop: `1px solid ${theme.border}` }}>
                {files.length === 0 ? (
                  <div style={{ padding: '24px 16px', textAlign: 'center', color: theme.textMuted, fontSize: theme.fsSm }}>
                    <div style={{ fontSize: 26, opacity: 0.3, marginBottom: 7 }}>📭</div>
                    暂无已上传文件
                  </div>
                ) : (
                  <div style={{ padding: '8px 10px' }}>
                    {files.map(f => (
                      <FileRow
                        key={f.name} file={f}
                        onDelete={handleDelete}
                        onQuickAttach={onQuickAttach || null}
                      />
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {tab === 'folder' && <FolderTab onFolderMounted={() => {}} />}
        </div>
      </div>
    </div>
  );
}
