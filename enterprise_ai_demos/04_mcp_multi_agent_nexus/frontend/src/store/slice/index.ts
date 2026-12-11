import { createSlice, type PayloadAction } from '@reduxjs/toolkit';
import type { NexusCounts, SessionHistoryItem } from '@/type/common';

export interface NexusState {
  activeModel: string;
  sessionId: string;
  memoryTurns: number;
  counts: NexusCounts;
  history: SessionHistoryItem[];
}

const initialState: NexusState = {
  activeModel: 'deepseek-flash',
  sessionId: `sess-${Math.random().toString(36).slice(2, 8)}`,
  memoryTurns: 0,
  counts: {
    regional_orders: 0,
    warehouse_inventory: 0,
    sop_documents: 0,
    hitl_approvals: 0,
  },
  history: [],
};

export const nexusSlice = createSlice({
  name: 'nexusFlow',
  initialState,
  reducers: {
    setActiveModel(state, action: PayloadAction<string>) {
      state.activeModel = action.payload;
    },
    setCounts(state, action: PayloadAction<NexusCounts>) {
      state.counts = action.payload;
    },
    setMemoryTurns(state, action: PayloadAction<number>) {
      state.memoryTurns = action.payload;
    },
    resetSession(state) {
      state.sessionId = `sess-${Math.random().toString(36).slice(2, 8)}`;
      state.memoryTurns = 0;
    },
    addHistory(state, action: PayloadAction<SessionHistoryItem>) {
      const rest = state.history.filter((h) => h.question !== action.payload.question);
      state.history = [action.payload, ...rest].slice(0, 10);
    },
    clearHistory(state) {
      state.history = [];
    },
  },
});

export const {
  setActiveModel,
  setCounts,
  setMemoryTurns,
  resetSession,
  addHistory,
  clearHistory,
} = nexusSlice.actions;

export default nexusSlice.reducer;

