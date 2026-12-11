import React, { Suspense } from 'react';

const LazyLoad = (Comp: React.LazyExoticComponent<any>): React.ReactNode => {
  return (
    <Suspense fallback={<div style={{ padding: 28, color: '#93a4cc' }}>正在加载 NexusFlow 指挥台...</div>}>
      <Comp />
    </Suspense>
  );
};

export default LazyLoad;

