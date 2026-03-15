/**
 * api.js — All REST calls in one place.
 *
 * Previously: fetch() scattered across 8 components with ad-hoc error handling.
 * Now: every component imports the named function it needs.
 *
 * Usage:
 *   import { api } from '../api';
 *   const convs = await api.conversations.list();
 */

async function req(path, opts = {}) {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  if (!res.ok) throw new Error(`${opts.method || 'GET'} ${path} → ${res.status}`);
  return res.json();
}

export const api = {

  conversations: {
    list:   ()           => req('/api/conversations'),
    create: (title, id)  => req('/api/conversations', { method: 'POST', body: JSON.stringify({ title, id }) }),
    rename: (id, title)  => req(`/api/conversations/${id}`, { method: 'PATCH', body: JSON.stringify({ title }) }),
    delete: (id)         => req(`/api/conversations/${id}`, { method: 'DELETE' }),
  },

  models: {
    list:   ()     => req('/api/models'),
    get:    ()     => req('/api/settings/models'),
    save:   (data) => req('/api/settings/models', { method: 'PUT', body: JSON.stringify(data) }),
  },

  settings: {
    getApi:  ()  => req('/api/settings/api'),
    saveApi: (d) => req('/api/settings/api', { method: 'PUT', body: JSON.stringify(d) }),
    getMcp:  ()  => req('/api/settings/mcp'),
    saveMcp: (d) => req('/api/settings/mcp', { method: 'PUT', body: JSON.stringify(d) }),
  },

  skills: {
    list:     () => req('/api/skills'),
    get:      (name) => req(`/api/skills/${encodeURIComponent(name)}`),
    reload:   () => req('/api/skills/refresh', { method: 'POST' }),
    refresh:  () => req('/api/skills/refresh', { method: 'POST' }),
    delete:   (name) => req(`/api/skills/${encodeURIComponent(name)}`, { method: 'DELETE' }),
    save:     (data) => req('/api/skills', { method: 'POST', body: JSON.stringify(data) }),
    generate: (content, filename = '', model = '') => {
      const fd = new FormData();
      fd.append('content',  content);
      fd.append('filename', filename);
      fd.append('model',    model);
      return fetch('/api/skills/generate', { method: 'POST', body: fd }).then(r => {
        if (!r.ok) return r.json().then(e => { throw new Error(e.detail || r.statusText); });
        return r.json();
      });
    },
    generateFromFile: (file, model = '') => {
      return new Promise((resolve, reject) => {
        // Extract text client-side for plain-text types; send raw content for others
        const ext = file.name.split('.').pop().toLowerCase();
        const reader = new FileReader();
        reader.onload = async (e) => {
          try {
            // For text-based files send raw text; for binary send base64 hint
            const isBinary = ['pdf','docx','doc','xlsx','xls'].includes(ext);
            const content  = isBinary
              ? `[Binary file: ${file.name}, size: ${(file.size/1024).toFixed(1)}KB. ` +
                `Please generate a skill for processing/analyzing this type of file.]`
              : (e.target.result || '');
            const result = await api.skills.generate(content, file.name, model);
            resolve(result);
          } catch (err) { reject(err); }
        };
        reader.onerror = () => reject(new Error('Failed to read file'));
        if (['pdf','docx','doc','xlsx','xls'].includes(ext)) {
          reader.readAsArrayBuffer(file);  // trigger size read
        } else {
          reader.readAsText(file, 'utf-8');
        }
      });
    },
  },

  tools: {
    list: () => req('/api/tools/list'),
  },

  uploads: {
    list:   ()      => req('/api/uploads'),
    delete: (name)  => req(`/api/uploads/${encodeURIComponent(name)}`, { method: 'DELETE' }),
    upload: (files) => {
      const fd = new FormData();
      files.forEach(f => fd.append('files', f));
      return fetch('/api/upload', { method: 'POST', body: fd }).then(r => r.json());
    },
  },

  toolspace: {
    list:         ()     => req('/api/toolspace'),
    downloadUrl:  (path) => `/api/toolspace/download?path=${encodeURIComponent(path)}`,
    deleteFile:   (path) => req(`/api/toolspace/file?path=${encodeURIComponent(path)}`, { method: 'DELETE' }),
    deleteFolder: (name) => req(`/api/toolspace/folder/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  },

  tasks: {
    list:   () => req('/api/tasks'),
    delete: (id) => req(`/api/tasks/${id}`, { method: 'DELETE' }),
  },

  system: {
    status:       () => req('/api/system/status'),
    gc:           () => req('/api/system/gc', { method: 'POST' }),
    reloadConfig: () => req('/api/config/reload', { method: 'POST' }),
  },

  search: {
    get:    ()     => req('/api/settings/search'),
    save:   (d)    => req('/api/settings/search', { method: 'PUT', body: JSON.stringify(d) }),
    test:   (id)   => req(`/api/settings/search/test/${id}`, { method: 'POST' }),
  },

  mcp: {
    list: () => req('/api/mcp/servers'),
    save: (d) => req('/api/mcp/servers', { method: 'PUT', body: JSON.stringify(d) }),
    test: (name) => req(`/api/mcp/test/${name}`, { method: 'POST' }),
  },
};
