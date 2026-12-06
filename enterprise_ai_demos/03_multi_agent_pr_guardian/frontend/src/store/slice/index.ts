import { createSlice, type PayloadAction } from '@reduxjs/toolkit';

/**
 * CodeHelm 全局状态切片（持久化记录激活模型与累计自愈通关战绩）
 */
export interface HelmStoreState {
  activeModel: string;
  totalPipelines: number;
  passedPipelines: number;
}

const initialState: HelmStoreState = {
  activeModel: 'deepseek-flash',
  totalPipelines: 0,
  passedPipelines: 0,
};

export const helmSlice = createSlice({
  name: 'codehelmGuardian',
  initialState,
  reducers: {
    setActiveModel(state, action: PayloadAction<string>) {
      state.activeModel = action.payload;
    },
    recordPipelineResult(state, action: PayloadAction<{ success: boolean; model?: string }>) {
      state.totalPipelines += 1;
      if (action.payload.success) {
        state.passedPipelines += 1;
      }
      if (action.payload.model) {
        state.activeModel = action.payload.model;
      }
    },
  },
});

export const { setActiveModel, recordPipelineResult } = helmSlice.actions;
export default helmSlice.reducer;
