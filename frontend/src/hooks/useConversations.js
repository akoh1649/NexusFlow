/**
 * useConversations v2 — conversation list + per-conversation messages.
 *
 * Persistence strategy (two layers):
 *   1. localStorage  — survives page reload immediately, zero latency
 *   2. REST API       — syncs metadata to server so it survives server restart too
 *
 * Messages are stored in localStorage only (server doesn't need them for display).
 * Agent/chat history blobs are managed server-side per conversation_id.
 */
import { useCallback, useEffect, useRef, useState } from 'react';

const API          = '/api';
const LS_CONVS_KEY = 'nexus_conversations';    // localStorage key for conversation list
const LS_MSGS_KEY  = 'nexus_messages';         // localStorage key for messageMap

// ── localStorage helpers ──────────────────────────────────────────────────────

function lsGet(key, fallback) {
  try {
    const v = localStorage.getItem(key);
    return v ? JSON.parse(v) : fallback;
  } catch { return fallback; }
}

function lsSet(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* quota */ }
}

// ── REST helpers ──────────────────────────────────────────────────────────────

async function apiFetch(path, opts = {}) {
  const res = await fetch(`${API}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  if (!res.ok) throw new Error(`API ${path} → ${res.status}`);
  return res.json();
}

// ── Hook ──────────────────────────────────────────────────────────────────────

export function useConversations() {
  // Initialise from localStorage immediately — no flicker on reload
  const [conversations, setConversations] = useState(() =>
    lsGet(LS_CONVS_KEY, []));
  const [activeId, setActiveId] = useState(null);
  const [messageMap, setMessageMap] = useState(() =>
    lsGet(LS_MSGS_KEY, {}));

  // Keep localStorage in sync whenever state changes
  const convRef = useRef(conversations);
  const msgRef  = useRef(messageMap);

  useEffect(() => {
    convRef.current = conversations;
    lsSet(LS_CONVS_KEY, conversations);
  }, [conversations]);

  useEffect(() => {
    msgRef.current = messageMap;
    // Only persist visible message types — drop large binary image data
    const slim = {};
    for (const [cid, msgs] of Object.entries(messageMap)) {
      slim[cid] = msgs.map(m => ({
        ...m,
        // Replace base64 image data with a placeholder to avoid localStorage quota
        images: (m.images || []).map(img => ({
          ...img, dataUrl: img.dataUrl?.startsWith('data:') ? '[image]' : img.dataUrl,
        })),
      }));
    }
    lsSet(LS_MSGS_KEY, slim);
  }, [messageMap]);

  // On mount: also load from server to catch any conversations created in other
  // tabs or sessions. Merge server list (server is authoritative for IDs).
  useEffect(() => {
    apiFetch('/conversations')
      .then(({ conversations: serverConvs }) => {
        if (!serverConvs?.length) return;
        setConversations(prev => {
          // Merge: server entries win on id collision; preserve local-only entries
          const byId = {};
          for (const c of prev)        byId[c.id] = c;
          for (const c of serverConvs) byId[c.id] = { ...byId[c.id], ...c };
          return Object.values(byId).sort((a, b) => b.updated_at - a.updated_at);
        });
      })
      .catch(() => { /* server might be offline; localStorage is enough */ });
  }, []);

  // ── Mutations ─────────────────────────────────────────────────────────────

  const createConversation = useCallback(async (title = '新对话') => {
    // Optimistic local create first so UI is instant
    const localConv = {
      id: crypto.randomUUID(), title,
      created_at: Date.now() / 1000,
      updated_at: Date.now() / 1000,
      message_count: 0,
    };
    setConversations(prev => [localConv, ...prev]);
    setActiveId(localConv.id);
    setMessageMap(prev => ({ ...prev, [localConv.id]: [] }));

    // Sync to server (best-effort)
    try {
      const serverConv = await apiFetch('/conversations', {
        method: 'POST',
        body: JSON.stringify({ title, id: localConv.id }),
      });
      // Replace local entry with server-confirmed entry (same id, server timestamps)
      setConversations(prev =>
        prev.map(c => c.id === localConv.id ? { ...c, ...serverConv } : c));
      return { ...localConv, ...serverConv };
    } catch {
      return localConv;
    }
  }, []);

  const deleteConversation = useCallback(async (id) => {
    setConversations(prev => prev.filter(c => c.id !== id));
    setMessageMap(prev => { const n = { ...prev }; delete n[id]; return n; });
    setActiveId(prev => (prev === id ? null : prev));
    apiFetch(`/conversations/${id}`, { method: 'DELETE' }).catch(() => {});
  }, []);

  const renameConversation = useCallback(async (id, title) => {
    setConversations(prev =>
      prev.map(c => c.id === id ? { ...c, title, updated_at: Date.now() / 1000 } : c));
    apiFetch(`/conversations/${id}`, {
      method: 'PATCH', body: JSON.stringify({ title }),
    }).catch(() => {});
  }, []);

  const addMessage = useCallback((convId, msg) => {
    if (!convId) return;
    setMessageMap(prev => ({
      ...prev,
      [convId]: [...(prev[convId] || []), msg],
    }));
    // Bump updated_at on the conversation
    setConversations(prev =>
      prev.map(c => c.id === convId
        ? { ...c, updated_at: Date.now() / 1000, message_count: (c.message_count || 0) + 1 }
        : c));
  }, []);

  const updateMessageById = useCallback((convId, msgId, updater) => {
    if (!convId || !msgId) return;
    setMessageMap(prev => {
      const msgs = prev[convId];
      if (!msgs) return prev;
      return {
        ...prev,
        [convId]: msgs.map(m =>
          m.id === msgId
            ? (typeof updater === 'function' ? updater(m) : { ...m, ...updater })
            : m),
      };
    });
  }, []);

  // Clear all local data (for debugging / privacy)
  const clearAll = useCallback(() => {
    lsSet(LS_CONVS_KEY, []);
    lsSet(LS_MSGS_KEY, {});
    setConversations([]);
    setMessageMap({});
    setActiveId(null);
  }, []);

  const messages = messageMap[activeId] || [];

  return {
    conversations,
    activeId,
    setActiveId,
    messages,
    messageMap,
    createConversation,
    deleteConversation,
    renameConversation,
    addMessage,
    updateMessageById,
    clearAll,
  };
}
