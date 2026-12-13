import { configureStore, createSlice, type PayloadAction } from '@reduxjs/toolkit';
import { useDispatch as useReduxDispatch, useSelector as useReduxSelector, type TypedUseSelectorHook } from 'react-redux';
import { AUTH_STORAGE_KEY } from '@/http/request';
import type { HitlApprovalItem, KBDocItem, SessionSummary, UserRole } from '@/type/common';

interface PlatformState {
  role: UserRole;
  currentSessionUid: string | null;
  model: string;
  mysqlDsn: string;
  redisMode: string;
  counts: Record<string, number>;
  sessions: SessionSummary[];
  documents: KBDocItem[];
  approvals: HitlApprovalItem[];
}

const initialRole = ((): UserRole => {
  try {
    const parsed = JSON.parse(localStorage.getItem(AUTH_STORAGE_KEY) || '{}');
    return parsed.role === 'analyst' ? 'analyst' : 'admin';
  } catch {
    return 'admin';
  }
})();

const initialState: PlatformState = {
  role: initialRole,
  currentSessionUid: null,
  model: 'deepseek-chat',
  mysqlDsn: '',
  redisMode: '',
  counts: {},
  sessions: [],
  documents: [],
  approvals: [],
};

const platformSlice = createSlice({
  name: 'platform',
  initialState,
  reducers: {
    setRole(state, action: PayloadAction<{ role: UserRole; token?: string }>) {
      state.role = action.payload.role;
      localStorage.setItem(
        AUTH_STORAGE_KEY,
        JSON.stringify({ role: action.payload.role, token: action.payload.token || '' })
      );
    },
    setCurrentSession(state, action: PayloadAction<string | null>) {
      state.currentSessionUid = action.payload;
    },
    hydrateMeta(state, action: PayloadAction<any>) {
      const d = action.payload;
      state.model = d.model || state.model;
      state.mysqlDsn = d.mysql_dsn || '';
      state.redisMode = d.redis_mode || '';
      state.counts = d.counts || {};
      state.sessions = d.sessions || [];
      state.documents = d.documents || [];
      state.approvals = d.approvals || [];
      if (d.current_user?.demo_jwt) {
        localStorage.setItem(
          AUTH_STORAGE_KEY,
          JSON.stringify({ role: state.role, token: d.current_user.demo_jwt })
        );
      }
    },
    setApprovals(state, action: PayloadAction<HitlApprovalItem[]>) {
      state.approvals = action.payload;
    },
    setDocuments(state, action: PayloadAction<KBDocItem[]>) {
      state.documents = action.payload;
    },
  },
});

export const { setRole, setCurrentSession, hydrateMeta, setApprovals, setDocuments } = platformSlice.actions;

export const store = configureStore({
  reducer: {
    platform: platformSlice.reducer,
  },
});

export type RootState = ReturnType<typeof store.getState>;
export type AppDispatch = typeof store.dispatch;

export const useDispatch = () => useReduxDispatch<AppDispatch>();
export const useSelector: TypedUseSelectorHook<RootState> = useReduxSelector;
