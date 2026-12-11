import React from 'react';
import { useDispatch, useSelector } from '@/store';
import { resetSession } from '@/store/slice';
import styles from './index.module.scss';

interface DefaultLayoutProps {
  children: React.ReactNode;
}

const DefaultLayout: React.FC<DefaultLayoutProps> = ({ children }) => {
  const dispatch = useDispatch();
  const { activeModel, sessionId, memoryTurns, history } = useSelector((state) => state.nexus);

  return (
    <div className={styles.layout}>
      <header className={styles.header}>
        <div className={styles.brand}>
          <span className={styles.logoIcon}>🌐</span>
          <span className={styles.brandTitle}>NexusFlow · MCP 多智能体协同中枢</span>
          <span className={styles.modelBadge}>Model: {activeModel}</span>
        </div>
        <div className={styles.metaInfo}>
          <span>Supervisor 并发编排</span>
          <span className={styles.divider}>·</span>
          <span>stdio JSON-RPC 2.0 MCP</span>
          <span className={styles.divider}>·</span>
          <span>Hybrid RAG 溯源</span>
          <span className={styles.divider}>·</span>
          <span>HITL 人工审批</span>
          <span className={styles.sessionChip} onClick={() => dispatch(resetSession())} title="点击开启新会话，重置短期记忆">
            🧠 会话 {sessionId} (记忆 {memoryTurns} 轮 · 点击重置)
          </span>
          <span className={styles.historyCount}>累计任务: {history.length}</span>
        </div>
      </header>
      <main className={styles.content}>{children}</main>
    </div>
  );
};

export default DefaultLayout;

