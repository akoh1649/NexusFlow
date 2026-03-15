/**
 * ToolSpace v2 — Structured File Manager
 *
 * Layout:
 *   ┌─────────────────────────────────────────────────┐
 *   │  Header: title · stats · search · view · close  │
 *   ├──────────┬──────────────────────────────────────┤
 *   │ Sidebar  │  Content area                        │
 *   │ • All    │  • Type filter tabs + sort            │
 *   │ • Tasks  │  • Breadcrumb                        │
 *   │ • Upload │  • Grid or List of files              │
 *   └──────────┴──────────────────────────────────────┘
 */
import { useCallback, useEffect, useState } from 'react';
import { theme } from '../theme';

const API = '';

const TYPE_META = {
  all:     { label: '全部',   icon: '🗂' },
  code:    { label: '代码',   icon: '💻' },
  data:    { label: '数据',   icon: '📊' },
  doc:     { label: '文档',   icon: '📄' },
  image:   { label: '图片',   icon: '🖼' },
  archive: { label: '压缩包', icon: '📦' },
  other:   { label: '其他',   icon: '📎' },
};

const EXT_LABEL = {
  '.py':'PY', '.js':'JS', '.jsx':'JSX', '.ts':'TS', '.tsx':'TSX',
  '.html':'HTM', '.css':'CSS', '.sh':'SH', '.bat':'BAT',
  '.csv':'CSV', '.xlsx':'XLS', '.xls':'XLS', '.json':'JSON', '.jsonl':'JSONL',
  '.pdf':'PDF', '.docx':'DOC', '.doc':'DOC', '.md':'MD', '.txt':'TXT',
  '.png':'PNG', '.jpg':'JPG', '.jpeg':'JPG', '.gif':'GIF', '.svg':'SVG',
  '.zip':'ZIP', '.tar':'TAR', '.gz':'GZ',
};

const EXT_COLOR = {
  '.py':'#3b82f6', '.js':'#f59e0b', '.jsx':'#06b6d4', '.ts':'#2563eb', '.tsx':'#0891b2',
  '.html':'#ea580c', '.css':'#8b5cf6', '.sh':'#475569',
  '.csv':'#16a34a', '.xlsx':'#15803d', '.json':'#d97706', '.jsonl':'#b45309',
  '.pdf':'#dc2626', '.docx':'#2563eb', '.md':'#475569', '.txt':'#64748b',
  '.png':'#ec4899', '.jpg':'#f43f5e', '.svg':'#8b5cf6',
  '.zip':'#92400e', '.tar':'#78350f',
};

function extBadge(ext) {
  return {
    label: EXT_LABEL[ext] || ext.replace('.','').toUpperCase().slice(0,4) || '?',
    color: EXT_COLOR[ext] || '#94a3b8',
  };
}

function fmtSize(b) {
  if (!b) return '0 B';
  if (b < 1024) return `${b} B`;
  if (b < 1048576) return `${(b/1024).toFixed(1)} KB`;
  return `${(b/1048576).toFixed(1)} MB`;
}

function fmtDate(ts) {
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  const diff = (Date.now() - d) / 1000;
  if (diff < 86400) return d.toLocaleTimeString('zh-CN', { hour:'2-digit', minute:'2-digit' });
  if (diff < 604800) return `${Math.floor(diff/86400)} 天前`;
  return d.toLocaleDateString('zh-CN', { month:'short', day:'numeric' });
}

function fmtDateFull(ts) {
  return ts ? new Date(ts*1000).toLocaleString('zh-CN') : '—';
}

// ─── File Card (grid view) ────────────────────────────────────────────────────
function FileCard({ file, onDownload, onDelete }) {
  const [hov, setHov] = useState(false);
  const { label, color } = extBadge(file.ext);
  return (
    <div
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      style={{
        position: 'relative', background: hov ? theme.bgElevated : theme.bgSurface,
        border: `1.5px solid ${hov ? theme.accent+'55' : theme.borderLight}`,
        borderRadius: 10, padding: '10px 12px', cursor: 'default',
        transition: 'all 0.12s', boxShadow: hov ? `0 2px 10px ${theme.accent}18` : 'none',
      }}
    >
      <div style={{
        display:'inline-flex', alignItems:'center', justifyContent:'center',
        background: color+'18', color, borderRadius:6, padding:'2px 7px',
        fontSize: theme.fsXs, fontWeight:800, letterSpacing:'0.5px', marginBottom:6,
        border:`1px solid ${color}33`,
      }}>{label}</div>
      <div style={{
        fontSize: theme.fsSm, fontWeight:600, color:theme.textPrimary, lineHeight:1.3,
        wordBreak:'break-all', display:'-webkit-box', WebkitLineClamp:2,
        WebkitBoxOrient:'vertical', overflow:'hidden', marginBottom:5, minHeight:32,
      }}>{file.name}</div>
      <div style={{ fontSize: theme.fsXs, color:theme.textMuted, display:'flex', gap:8 }}>
        <span>{fmtSize(file.size)}</span>
        <span>·</span>
        <span title={fmtDateFull(file.modified)}>{fmtDate(file.modified)}</span>
      </div>
      {file.subfolder && (
        <div style={{ marginTop:5, fontSize: theme.fsXs, color:theme.textMuted,
                      background:theme.bgSurface, borderRadius:4, padding:'1px 5px',
                      display:'inline-block' }}>
          📁 {file.subfolder}
        </div>
      )}
      {hov && (
        <div style={{ position:'absolute', bottom:8, right:8, display:'flex', gap:4 }}>
          <button onClick={() => onDownload(file)} style={aBtnStyle(theme.accent, theme.accentAlpha)}>↓ 下载</button>
          <button onClick={() => onDelete(file)}   style={aBtnStyle(theme.danger, theme.dangerBg)}>×</button>
        </div>
      )}
    </div>
  );
}

// ─── List Row ─────────────────────────────────────────────────────────────────
function ListRow({ file, onDownload, onDelete }) {
  const [hov, setHov] = useState(false);
  const { label, color } = extBadge(file.ext);
  return (
    <div
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      style={{
        display:'flex', alignItems:'center', gap:10, padding:'7px 10px',
        borderRadius:8, background: hov ? theme.bgHover : 'transparent',
        border:`1px solid ${hov ? theme.borderLight : 'transparent'}`,
        transition:'all 0.1s',
      }}
    >
      <span style={{
        fontSize: theme.fsXs, fontWeight:800, padding:'2px 6px', borderRadius:5,
        background:color+'18', color, border:`1px solid ${color}33`,
        flexShrink:0, minWidth:32, textAlign:'center',
      }}>{label}</span>
      <div style={{ flex:1, minWidth:0 }}>
        <div style={{ fontSize: theme.fsMd, fontWeight:500, color:theme.textPrimary,
                      overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>
          {file.name}
        </div>
        {file.subfolder && <div style={{ fontSize: theme.fsXs, color:theme.textMuted }}>📁 {file.subfolder}</div>}
      </div>
      <span style={{ fontSize: theme.fsSm, color:theme.textMuted, flexShrink:0 }}>{fmtSize(file.size)}</span>
      <span style={{ fontSize: theme.fsSm, color:theme.textMuted, flexShrink:0 }}>{fmtDate(file.modified)}</span>
      {hov && (
        <div style={{ display:'flex', gap:4, flexShrink:0 }}>
          <button onClick={() => onDownload(file)} style={aBtnStyle(theme.accent, theme.accentAlpha)}>↓</button>
          <button onClick={() => onDelete(file)}   style={aBtnStyle(theme.danger, theme.dangerBg)}>×</button>
        </div>
      )}
    </div>
  );
}

function aBtnStyle(color, bg) {
  return {
    padding:'3px 9px', borderRadius:6, fontSize: theme.fsXs, fontWeight:700,
    border:`1px solid ${color}44`, background:bg, color,
    cursor:'pointer', fontFamily:'inherit',
  };
}

// ─── Sidebar folder row ───────────────────────────────────────────────────────
function FolderRow({ folder, selected, onClick, onDelete }) {
  const [hov, setHov] = useState(false);
  const [delHov, setDelHov] = useState(false);
  const isSel = selected === folder.id;
  return (
    <div
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      onClick={onClick}
      style={{
        display:'flex', alignItems:'center', gap:6, padding:'7px 10px',
        borderRadius:8, cursor:'pointer',
        background: isSel ? theme.accentAlpha : hov ? theme.bgHover : 'transparent',
        transition:'background 0.1s', marginBottom:2,
      }}
    >
      <span style={{ fontSize: theme.fsMd, flexShrink:0 }}>📁</span>
      <div style={{ flex:1, minWidth:0 }}>
        <div style={{
          fontSize: theme.fsSm, fontWeight: isSel ? 700 : 500,
          color: isSel ? theme.accent : theme.textPrimary,
          overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap',
        }}>{folder.label}</div>
        <div style={{ fontSize: theme.fsXs, color:theme.textMuted, marginTop:1 }}>
          {folder.file_count} 个 · {fmtSize(folder.total_size)}
        </div>
      </div>
      <div style={{ display:'flex', flexDirection:'column', alignItems:'flex-end', gap:2 }}>
        <span style={{ fontSize: theme.fsXs, color:theme.textMuted, whiteSpace:'nowrap' }}>
          {fmtDate(folder.date)}
        </span>
        {(hov || isSel) && (
          <button
            onMouseEnter={() => setDelHov(true)}
            onMouseLeave={() => setDelHov(false)}
            onClick={e => { e.stopPropagation(); onDelete(folder); }}
            style={{ fontSize: theme.fsSm, color: delHov ? theme.danger : theme.textMuted,
                     background:'none', border:'none', cursor:'pointer', padding:'0 2px' }}>
            🗑
          </button>
        )}
      </div>
    </div>
  );
}

// ─── Storage bar ─────────────────────────────────────────────────────────────
function StorageBar({ folders }) {
  const total = folders.reduce((s, f) => s + f.total_size, 0);
  if (!total) return null;
  const COLORS = [theme.accent, theme.success, theme.warning, '#7c3aed', '#0369a1', theme.danger];
  let acc = 0;
  const segs = folders.slice(0,6).map((f,i) => {
    const pct = (f.total_size / total) * 100;
    const seg = { folder:f, pct, color:COLORS[i % COLORS.length] };
    acc += pct;
    return seg;
  });
  return (
    <div style={{ padding:'10px 14px', borderBottom:`1px solid ${theme.borderLight}` }}>
      <div style={{ fontSize: theme.fsXs, color:theme.textMuted, marginBottom:5,
                    display:'flex', justifyContent:'space-between' }}>
        <span>存储占用</span><span>{fmtSize(total)}</span>
      </div>
      <div style={{ height:6, borderRadius:99, overflow:'hidden',
                    background:theme.bgSurface, display:'flex' }}>
        {segs.map((s,i) => (
          <div key={i} title={`${s.folder.label}: ${fmtSize(s.folder.total_size)}`}
            style={{ width:`${s.pct}%`, background:s.color, transition:'width 0.3s' }} />
        ))}
      </div>
    </div>
  );
}

// ─── Main export ─────────────────────────────────────────────────────────────
export function ToolSpace({ open, onClose }) {
  const [data,    setData]    = useState({ folders:[], uploads:[], stats:{} });
  const [loading, setLoading] = useState(false);
  const [selFolder, setSelFolder] = useState(null);
  const [typeFilter, setTypeFilter] = useState('all');
  const [sort,    setSort]    = useState('date');
  const [search,  setSearch]  = useState('');
  const [view,    setView]    = useState('grid');

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const r = await fetch(`${API}/api/toolspace`);
      setData(await r.json());
    } catch (e) { console.error(e); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { if (open) refresh(); }, [open, refresh]);

  const handleDownload = (file) => {
    const a = document.createElement('a');
    a.href = `${API}/api/toolspace/download?path=${encodeURIComponent(file.path)}`;
    a.download = file.name; a.click();
  };

  const handleDeleteFile = async (file) => {
    if (!window.confirm(`删除 "${file.name}"？`)) return;
    await fetch(`${API}/api/toolspace/file?path=${encodeURIComponent(file.path)}`, { method:'DELETE' });
    refresh();
  };

  const handleDeleteFolder = async (folder) => {
    if (!window.confirm(`删除文件夹 "${folder.label}"（${folder.file_count} 个文件）？`)) return;
    await fetch(`${API}/api/toolspace/folder/${encodeURIComponent(folder.id)}`, { method:'DELETE' });
    if (selFolder === folder.id) setSelFolder(null);
    refresh();
  };

  const { folders, uploads, stats } = data;

  // Build file list
  let baseFiles = [];
  if (selFolder === '__uploads__') {
    baseFiles = uploads;
  } else if (selFolder) {
    const f = folders.find(f => f.id === selFolder);
    baseFiles = f ? f.files : [];
  } else {
    folders.forEach(f => baseFiles.push(...f.files));
  }

  if (typeFilter !== 'all') baseFiles = baseFiles.filter(f => f.type === typeFilter);
  if (search.trim()) {
    const q = search.toLowerCase();
    baseFiles = baseFiles.filter(f => f.name.toLowerCase().includes(q));
  }

  const sorted = [...baseFiles].sort((a, b) =>
    sort === 'name' ? a.name.localeCompare(b.name) :
    sort === 'size' ? b.size - a.size :
    b.modified - a.modified
  );

  const typeCounts = {};
  baseFiles.forEach(f => { typeCounts[f.type] = (typeCounts[f.type]||0) + 1; });

  const allCount = folders.reduce((s,f) => s + f.file_count, 0);
  const currentFolder = selFolder && selFolder !== '__uploads__'
    ? folders.find(f => f.id === selFolder) : null;

  if (!open) return null;

  return (
    <>
      <div onClick={onClose} style={{
        position:'fixed', inset:0, zIndex:200,
        background:'rgba(0,0,0,0.22)', backdropFilter:'blur(3px)',
      }} />

      <div style={{
        position:'fixed', top:0, right:0, bottom:0, width:700, zIndex:201,
        background:theme.bgSurface, borderLeft:`1px solid ${theme.border}`,
        display:'flex', flexDirection:'column',
        boxShadow:'-8px 0 40px rgba(0,0,0,0.12)',
        fontFamily:theme.fontSans,
      }}>
        {/* Header */}
        <div style={{
          padding:'13px 16px', borderBottom:`1px solid ${theme.border}`,
          background:theme.bgSurface, display:'flex', alignItems:'center', gap:9,
        }}>
          <span style={{ fontSize:20 }}>🗂</span>
          <div style={{ flex:1 }}>
            <div style={{ fontSize: theme.fsMd, fontWeight:700, color:theme.textPrimary }}>文件管理器</div>
            <div style={{ fontSize: theme.fsXs, color:theme.textMuted, marginTop:1 }}>
              {stats.folder_count||0} 个任务 · {stats.total_files||0} 个文件 · {fmtSize(stats.total_size||0)}
            </div>
          </div>
          <input
            placeholder="搜索文件名…"
            value={search}
            onChange={e => setSearch(e.target.value)}
            style={{
              width:160, padding:'6px 11px', borderRadius:8,
              border:`1.5px solid ${search ? theme.accent+'88' : theme.border}`,
              background:theme.bgSurface, fontSize: theme.fsSm, fontFamily:'inherit',
              color:theme.textPrimary, outline:'none',
            }}
          />
          <div style={{ display:'flex', border:`1px solid ${theme.border}`,
                        borderRadius:8, overflow:'hidden' }}>
            {[['grid','⊞'],['list','☰']].map(([v,icon]) => (
              <button key={v} onClick={() => setView(v)} style={{
                padding:'5px 9px', border:'none', cursor:'pointer',
                background: view===v ? theme.accentAlpha : theme.bgSurface,
                color: view===v ? theme.accent : theme.textMuted,
                fontSize: theme.fsMd, fontFamily:'inherit',
              }}>{icon}</button>
            ))}
          </div>
          <button onClick={refresh}
            style={{ width:30, height:30, borderRadius:7, border:`1px solid ${theme.border}`,
                     background:theme.bgSurface, cursor:'pointer', fontSize: theme.fsMd, color:theme.textMuted }}>↻</button>
          <button onClick={onClose}
            style={{ width:30, height:30, border:'none', background:'transparent',
                     cursor:'pointer', fontSize: theme.fsXl, color:theme.textMuted }}>✕</button>
        </div>

        <div style={{ display:'flex', flex:1, overflow:'hidden' }}>
          {/* Sidebar */}
          <div style={{
            width:210, flexShrink:0, borderRight:`1px solid ${theme.border}`,
            background:theme.bgSurface, overflowY:'auto',
          }}>
            <StorageBar folders={folders} />
            <div style={{ padding:'8px 8px 4px' }}>
              {/* All files */}
              <div onClick={() => setSelFolder(null)} style={{
                display:'flex', alignItems:'center', gap:7, padding:'7px 10px',
                borderRadius:8, cursor:'pointer', marginBottom:4,
                background: selFolder===null ? theme.accentAlpha : 'transparent',
              }}>
                <span style={{ fontSize: theme.fsMd }}>🗂</span>
                <div style={{ flex:1 }}>
                  <div style={{ fontSize: theme.fsSm, fontWeight: selFolder===null ? 700 : 500,
                                color: selFolder===null ? theme.accent : theme.textPrimary }}>
                    全部文件
                  </div>
                </div>
                <span style={{ fontSize: theme.fsXs, color:theme.textMuted,
                               background:theme.bgSurface, borderRadius:99, padding:'1px 6px' }}>
                  {allCount}
                </span>
              </div>

              {/* Task folders */}
              {folders.length > 0 && <>
                <div style={{ fontSize: theme.fsXs, fontWeight:700, color:theme.textMuted,
                              textTransform:'uppercase', letterSpacing:'0.7px',
                              padding:'6px 10px 4px' }}>
                  任务文件夹
                </div>
                {folders.map(folder => (
                  <FolderRow
                    key={folder.id} folder={folder}
                    selected={selFolder}
                    onClick={() => setSelFolder(folder.id)}
                    onDelete={handleDeleteFolder}
                  />
                ))}
              </>}

              {/* Uploads */}
              {uploads.length > 0 && <>
                <div style={{ fontSize: theme.fsXs, fontWeight:700, color:theme.textMuted,
                              textTransform:'uppercase', letterSpacing:'0.7px',
                              padding:'10px 10px 4px' }}>
                  上传文件
                </div>
                <div onClick={() => setSelFolder('__uploads__')} style={{
                  display:'flex', alignItems:'center', gap:7, padding:'7px 10px',
                  borderRadius:8, cursor:'pointer',
                  background: selFolder==='__uploads__' ? theme.accentAlpha : 'transparent',
                }}>
                  <span style={{ fontSize: theme.fsMd }}>📤</span>
                  <div style={{ flex:1 }}>
                    <div style={{ fontSize: theme.fsSm, fontWeight: selFolder==='__uploads__' ? 700 : 500,
                                  color: selFolder==='__uploads__' ? theme.accent : theme.textPrimary }}>
                      上传的文件
                    </div>
                  </div>
                  <span style={{ fontSize: theme.fsXs, color:theme.textMuted,
                                 background:theme.bgSurface, borderRadius:99, padding:'1px 6px' }}>
                    {uploads.length}
                  </span>
                </div>
              </>}
            </div>
          </div>

          {/* Content */}
          <div style={{ flex:1, display:'flex', flexDirection:'column', overflow:'hidden' }}>
            {/* Type filter + sort */}
            <div style={{
              padding:'8px 12px', borderBottom:`1px solid ${theme.borderLight}`,
              background:theme.bgSurface, display:'flex', alignItems:'center', gap:7, flexWrap:'wrap',
            }}>
              <div style={{ display:'flex', gap:4, flex:1, flexWrap:'wrap' }}>
                {Object.entries(TYPE_META).map(([type, meta]) => {
                  const count = typeCounts[type] || 0;
                  if (type !== 'all' && !count) return null;
                  return (
                    <button key={type} onClick={() => setTypeFilter(type)} style={{
                      padding:'3px 9px', borderRadius:99, fontSize: theme.fsSm, fontWeight:600,
                      cursor:'pointer',
                      border:`1.5px solid ${typeFilter===type ? theme.accent : theme.borderLight}`,
                      background: typeFilter===type ? theme.accentAlpha : 'transparent',
                      color: typeFilter===type ? theme.accent : theme.textSecondary,
                      fontFamily:'inherit',
                    }}>
                      {meta.icon} {meta.label}
                      {type !== 'all' && count > 0 &&
                        <span style={{ marginLeft:4, opacity:0.7 }}>({count})</span>}
                    </button>
                  );
                })}
              </div>
              <select value={sort} onChange={e => setSort(e.target.value)} style={{
                fontSize: theme.fsSm, padding:'4px 7px', borderRadius:7,
                border:`1px solid ${theme.border}`, background:theme.bgSurface,
                color:theme.textSecondary, fontFamily:'inherit', cursor:'pointer',
              }}>
                <option value="date">最新优先</option>
                <option value="name">按名称</option>
                <option value="size">按大小</option>
              </select>
            </div>

            {/* Breadcrumb */}
            <div style={{
              padding:'6px 14px', fontSize: theme.fsSm, color:theme.textMuted,
              display:'flex', alignItems:'center', gap:6,
              borderBottom:`1px solid ${theme.borderLight}`, background:theme.bgElevated,
            }}>
              <span style={{ cursor:'pointer', color:selFolder ? theme.accent : theme.textPrimary,
                             fontWeight: selFolder ? 500 : 600 }}
                onClick={() => setSelFolder(null)}>
                WorkDatabase
              </span>
              {currentFolder && <>
                <span>›</span>
                <span style={{ color:theme.textPrimary, fontWeight:600 }}>{currentFolder.label}</span>
                <span style={{ fontSize: theme.fsXs, color:theme.textMuted }}>
                  {fmtDateFull(currentFolder.date)}
                </span>
              </>}
              {selFolder === '__uploads__' && <>
                <span>›</span>
                <span style={{ color:theme.textPrimary, fontWeight:600 }}>上传的文件</span>
              </>}
              <span style={{ marginLeft:'auto', color:theme.textMuted }}>
                {sorted.length} 个文件
              </span>
            </div>

            {/* Files */}
            <div style={{ flex:1, overflowY:'auto', padding:12 }}>
              {loading && (
                <div style={{ textAlign:'center', padding:40, color:theme.textMuted }}>加载中…</div>
              )}
              {!loading && sorted.length === 0 && (
                <div style={{ textAlign:'center', padding:'50px 20px', color:theme.textMuted }}>
                  <div style={{ fontSize:40, marginBottom:12 }}>{search ? '🔍' : '📭'}</div>
                  <div style={{ fontWeight:600, fontSize: theme.fsMd, marginBottom:5 }}>
                    {search ? '没有匹配的文件' : '此处为空'}
                  </div>
                  <div style={{ fontSize: theme.fsSm }}>
                    {search ? `搜索词 "${search}" 无结果` : '运行任务后，生成的文件会出现在这里'}
                  </div>
                </div>
              )}
              {!loading && sorted.length > 0 && view === 'grid' && (
                <div style={{
                  display:'grid',
                  gridTemplateColumns:'repeat(auto-fill, minmax(148px, 1fr))',
                  gap:10,
                }}>
                  {sorted.map(f => (
                    <FileCard key={f.id} file={f}
                      onDownload={handleDownload} onDelete={handleDeleteFile} />
                  ))}
                </div>
              )}
              {!loading && sorted.length > 0 && view === 'list' && (
                <div style={{ display:'flex', flexDirection:'column', gap:2 }}>
                  {sorted.map(f => (
                    <ListRow key={f.id} file={f}
                      onDownload={handleDownload} onDelete={handleDeleteFile} />
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
