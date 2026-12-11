import React from 'react';
import { Link } from 'react-router-dom';

const NotFound: React.FC = () => (
  <div style={{ padding: 60, textAlign: 'center' }}>
    <h2>404 · 页面不存在</h2>
    <p style={{ marginTop: 12 }}>
      <Link to="/home" style={{ color: '#4f8cff' }}>
        返回 NexusFlow 协同指挥台
      </Link>
    </p>
  </div>
);

export default NotFound;

