import { createSlice, type PayloadAction } from '@reduxjs/toolkit';
import type { BiTableCounts, QueryHistoryItem } from '@/type/common';

/**
 * DataPulse BI 全局状态切片（基于 kevinzzz-cli 内置的 Redux Toolkit + redux-persist）
 * - 保存后端模型信息、KPI 统计数字与用户最近的历史提问记录（刷新页面不丢失）
 */
export interface BiState {
  /** 当前后端实际激活的大模型名称 */
  activeModel: string;
  /** 数据库 4 张业务表记录数 */
  counts: BiTableCounts;
  /** 最近执行的自然语言查询历史（最多保留 12 条） */
  history: QueryHistoryItem[];
}

const initialState: BiState = {
  activeModel: 'deepseek-flash',
  counts: {
    customers: 0,
    products: 0,
    orders: 0,
    order_items: 0,
  },
  history: [],
};

export const biSlice = createSlice({
  name: 'datapulseBi',
  initialState,
  reducers: {
    /** 更新模型名称 */
    setActiveModel(state, action: PayloadAction<string>) {
      state.activeModel = action.payload;
    },
    /** 更新顶部 4 张业务表 KPI 行数 */
    setTableCounts(state, action: PayloadAction<BiTableCounts>) {
      state.counts = action.payload;
    },
    /** 新增一条历史查询记录（按问题去重并置顶） */
    addQueryHistory(state, action: PayloadAction<QueryHistoryItem>) {
      const filtered = state.history.filter((item) => item.question !== action.payload.question);
      state.history = [action.payload, ...filtered].slice(0, 12);
    },
    /** 清空本地历史提问记录 */
    clearQueryHistory(state) {
      state.history = [];
    },
  },
});

export const { setActiveModel, setTableCounts, addQueryHistory, clearQueryHistory } =
  biSlice.actions;
export default biSlice.reducer;
