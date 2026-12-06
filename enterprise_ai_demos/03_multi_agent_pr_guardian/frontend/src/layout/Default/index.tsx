import React from 'react';
import { useSelector } from '@/store';
import styles from './index.module.scss';

interface DefaultLayoutProps {
  children: React.ReactNode;
}

/**
 * CodeHelm 顶部导航布局（实时展示模型名称与本地累计流水线通关统计）
 */
const DefaultLayout: React.FC<DefaultLayoutProps> = ({ children }) => {
  const { activeModel, totalPipelines, passedPipelines } = useSelector((state) => state.helm);

  return (
    <div className={styles.layout}>
      <header className={styles.header}>
        <div className={styles.brand}>
          <span className={styles.logoIcon}>🛡️</span>
          <span className={styles.brandTitle}>CodeHelm 多智能体 PR 审查与自动修复流水线</span>
          <span className={styles.modelPill}>Model: {activeModel}</span>
        </div>
        <div className={styles.rightMeta}>
          <span>Security + Perf 双专家并发会诊</span>
          <span className={styles.sep}>·</span>
          <span>隔离沙箱 unittest 自愈验收</span>
          <span className={styles.statBadge}>
            累计通关: {passedPipelines} / {totalPipelines}
          </span>
        </div>
      </header>
      <main className={styles.content}>{children}</main>
    </div>
  );
};

export default DefaultLayout;
