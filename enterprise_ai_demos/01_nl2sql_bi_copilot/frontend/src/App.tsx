import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import Router from './router/index';
import api from '@/api';

declare global {
  interface Window {
    $api: typeof api;
  }
}

/**
 * 保留 kevinzzz-cli 脚手架约定：在 window.$api 挂载全局 API 实例便于调试与调用
 */
window.$api = { ...api };

function App() {
  return (
    <BrowserRouter>
      <Router />
    </BrowserRouter>
  );
}

export default App;
