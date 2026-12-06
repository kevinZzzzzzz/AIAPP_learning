import React from 'react';
import { useSelector } from '@/store';
import styles from './index.module.scss';

interface DefaultLayoutProps {
  children: React.ReactNode;
}

/**
 * 企业级顶部吸顶导航布局（读取 Redux 中的实时模型名与累计分析次数）
 */
const DefaultLayout: React.FC<DefaultLayoutProps> = ({ children }) => {
  const { activeModel, history } = useSelector((state) => state.bi);

  return (
    <div className={styles.layout}>
      <header className={styles.header}>
        <div className={styles.brand}>
          <span className={styles.logoIcon}>📊</span>
          <span className={styles.brandTitle}>DataPulse ChatBI</span>
          <span className={styles.modelBadge}>Model: {activeModel}</span>
        </div>
        <div className={styles.metaInfo}>
          <span className={styles.tagItem}>Text-to-SQL</span>
          <span className={styles.divider}>·</span>
          <span className={styles.tagItem}>SQLite mode=ro 物理只读沙箱</span>
          <span className={styles.divider}>·</span>
          <span className={styles.tagItem}>Generative UI 动态图表</span>
          <span className={styles.historyCount}>已沉淀查询: {history.length} 条</span>
        </div>
      </header>
      <main className={styles.content}>{children}</main>
    </div>
  );
};

export default DefaultLayout;
