import React from 'react';
import { useSelector } from '@/store';
import styles from './index.module.scss';

interface DefaultLayoutProps {
  children: React.ReactNode;
}

/**
 * OpsMind 顶部工作台状态栏（实时展示当前模型、混合索引切片总量与累计售后工单数）
 */
const DefaultLayout: React.FC<DefaultLayoutProps> = ({ children }) => {
  const { activeModel, chunkCount, tickets } = useSelector((state) => state.ops);

  return (
    <div className={styles.layout}>
      <header className={styles.header}>
        <div className={styles.brand}>
          <span className={styles.logoIcon}>🎧</span>
          <span className={styles.brandTitle}>OpsMind 企业智能客服与工单中心</span>
          <span className={styles.modelTag}>Model: {activeModel}</span>
        </div>
        <div className={styles.rightMeta}>
          <span>BM25 + N-gram 向量 RRF 混合检索</span>
          <span className={styles.sep}>·</span>
          <span className={styles.metricPill}>📚 知识切片: {chunkCount}</span>
          <span className={styles.metricPill}>🎫 累计工单: {tickets.length}</span>
        </div>
      </header>
      <main className={styles.content}>{children}</main>
    </div>
  );
};

export default DefaultLayout;
