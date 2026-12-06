import { createSlice, type PayloadAction } from '@reduxjs/toolkit';
import type { CustomerOrder, SupportTicket } from '@/type/common';

/**
 * OpsMind 全局业务状态切片（管理实时工单表、订单表、知识库规模与当前高亮的引用角标）
 */
export interface OpsStoreState {
  activeModel: string;
  chunkCount: number;
  orders: CustomerOrder[];
  tickets: SupportTicket[];
  /** 用户点击回复中的 [SOP-xx#Px] 角标时，用于高亮右侧对应的知识切片卡片 */
  highlightedChunkId: string;
}

const initialState: OpsStoreState = {
  activeModel: 'deepseek-flash',
  chunkCount: 0,
  orders: [],
  tickets: [],
  highlightedChunkId: '',
};

export const opsSlice = createSlice({
  name: 'opsmindDesk',
  initialState,
  reducers: {
    /** 同步全量后端状态（初始化与每次对话完成后更新） */
    syncWorkspaceState(
      state,
      action: PayloadAction<{
        model?: string;
        chunkCount?: number;
        orders?: CustomerOrder[];
        tickets?: SupportTicket[];
      }>
    ) {
      const { model, chunkCount, orders, tickets } = action.payload;
      if (model) state.activeModel = model;
      if (typeof chunkCount === 'number') state.chunkCount = chunkCount;
      if (orders) state.orders = orders;
      if (tickets) state.tickets = tickets;
    },
    /** 热添加知识文档后递增总切片数 */
    incrementChunkCount(state, action: PayloadAction<number>) {
      state.chunkCount += action.payload;
    },
    /** 设置右侧当前高亮定位的 SOP 切片 ID */
    setHighlightedChunkId(state, action: PayloadAction<string>) {
      state.highlightedChunkId = action.payload;
    },
  },
});

export const { syncWorkspaceState, incrementChunkCount, setHighlightedChunkId } = opsSlice.actions;
export default opsSlice.reducer;
