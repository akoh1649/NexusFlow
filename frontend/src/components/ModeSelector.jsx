// Mode tabs are now in InputBar — ModeSelector strip is removed from layout.
// This file kept for the modeToAppState export which App.jsx uses.

export function modeToAppState(uiMode) {
  if (uiMode === 'swarm_offtime') return { mode:'swarm', commMode:'offtime' };
  if (uiMode === 'swarm_ontime')  return { mode:'swarm', commMode:'ontime' };
  return { mode: uiMode || 'agent', commMode: null };
}

export function ModeSelector() { return null; }
