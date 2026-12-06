import React, { Suspense } from 'react';
import ReactDOM from 'react-dom/client';
import { Provider } from 'react-redux';
import { PersistGate } from 'redux-persist/integration/react';
import App from './App';
import store, { persistor } from './store';
import './index.scss';

/**
 * 应用入口：挂载 Redux 状态容器、持久化网关与懒加载边界
 */
const root = ReactDOM.createRoot(document.getElementById('root') as HTMLElement);
root.render(
  <Provider store={store}>
    <PersistGate loading={null} persistor={persistor}>
      <Suspense fallback={<div style={{ padding: 24, color: '#93a4cc' }}>正在加载 DataPulse BI...</div>}>
        <App />
      </Suspense>
    </PersistGate>
  </Provider>
);
