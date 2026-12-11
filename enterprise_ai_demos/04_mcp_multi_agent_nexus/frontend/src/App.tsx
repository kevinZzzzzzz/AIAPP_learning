import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import Router from './router/index';
import api from '@/api';

declare global {
  interface Window {
    $api: typeof api;
  }
}

window.$api = { ...api };

function App() {
  return (
    <BrowserRouter>
      <Router />
    </BrowserRouter>
  );
}

export default App;

