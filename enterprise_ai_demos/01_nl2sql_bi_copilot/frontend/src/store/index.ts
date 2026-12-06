import { configureStore, combineReducers } from '@reduxjs/toolkit';
import { persistStore, persistReducer } from 'redux-persist';
import {
  type TypedUseSelectorHook,
  useDispatch as useReduxDispatch,
  useSelector as useReduxSelector,
} from 'react-redux';
import storage from 'redux-persist/lib/storage';
import biReducer from './slice';

/**
 * Redux Store 配置（沿用 kevinzzz-cli 脚手架架构，开启本地持久化存储）
 */
const rootReducer = combineReducers({
  bi: biReducer,
});

const persistConfig = {
  key: 'datapulse_bi_store_v1',
  storage,
};

const persistedReducer = persistReducer(persistConfig, rootReducer);

export const store = configureStore({
  reducer: persistedReducer,
  middleware: (getDefaultMiddleware) =>
    getDefaultMiddleware({
      // 关闭序列化校验以兼容 redux-persist 的内部 Action
      serializableCheck: false,
    }),
});

export const persistor = persistStore(store);

export type RootState = ReturnType<typeof store.getState>;
export type AppDispatch = typeof store.dispatch;
export const useDispatch = () => useReduxDispatch<AppDispatch>();
export const useSelector: TypedUseSelectorHook<RootState> = useReduxSelector;

export default store;
