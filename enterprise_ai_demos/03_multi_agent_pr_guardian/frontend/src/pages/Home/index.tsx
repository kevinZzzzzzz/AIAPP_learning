import React, { useEffect, useRef, useState } from 'react';
import api from '@/api';
import { useDispatch } from '@/store';
import { recordPipelineResult, setActiveModel } from '@/store/slice';
import type {
  ChallengeItem,
  FixAttemptPayload,
  PipelineStageKey,
} from '@/type/common';
import AgentMarkdown from './components/AgentMarkdown';
import DiffViewer from './components/DiffViewer';
import styles from './index.module.scss';

/** 顶部可视化流水线阶段定义 */
const PIPELINE_STEPS: { key: PipelineStageKey; label: string }[] = [
  { key: 'pre_test', label: '1. 红队单测复现漏洞' },
  { key: 'parallel_audit', label: '2. Security + Perf 并发会诊' },
  { key: 'fixing', label: '3. Fixer 生成补丁与沙箱回归' },
  { key: 'done', label: '4. 100% PASS 闭环验收' },
];

const STAGE_ORDER: Record<PipelineStageKey, number> = {
  idle: 0,
  pre_test: 1,
  parallel_audit: 2,
  fixing: 3,
  done: 4,
};

/**
 * CodeHelm 多智能体代码审计与沙箱自愈流水线主控页
 * 左栏：生产事故靶场切换器 + 可编辑业务源码编辑器 + 可编辑 unittest 红队套件编辑器
 * 右栏：4 阶段 Stepper 状态机 + 修复前后单测终端对比 + 双专家并发审计卡片 + 多轮 Diff 补丁对比与一键采纳
 */
const Home: React.FC = () => {
  const dispatch = useDispatch();

  const [challenges, setChallenges] = useState<Record<string, ChallengeItem>>({});
  const [activeKey, setActiveKey] = useState<string>('flash_sale');
  const [buggyCode, setBuggyCode] = useState<string>('');
  const [testCode, setTestCode] = useState<string>('');

  // 流水线实时运行状态
  const [running, setRunning] = useState<boolean>(false);
  const [currentStage, setCurrentStage] = useState<PipelineStageKey>('idle');
  const [bannerText, setBannerText] = useState<string>('等待启动 Multi-Agent 自动化审查与修复流水线...');
  const [pipelineSuccess, setPipelineSuccess] = useState<boolean | null>(null);

  const [preTestOutput, setPreTestOutput] = useState<string>('尚未运行');
  const [secReport, setSecReport] = useState<string>('');
  const [perfReport, setPerfReport] = useState<string>('');
  const [fixAttempts, setFixAttempts] = useState<FixAttemptPayload[]>([]);
  const [selectedAttemptIdx, setSelectedAttemptIdx] = useState<number>(0);
  const [connError, setConnError] = useState<string>('');
  const [appliedToast, setAppliedToast] = useState<string>('');

  const abortRef = useRef<AbortController | null>(null);

  /** 页面初始化：拉取后端内置的两大线上事故代码靶场 */
  useEffect(() => {
    api
      .getChallenges()
      .then((res) => {
        setConnError('');
        dispatch(setActiveModel(res.model));
        setChallenges(res.challenges);
        const defaultChallenge = res.challenges.flash_sale || Object.values(res.challenges)[0];
        if (defaultChallenge) {
          setBuggyCode(defaultChallenge.buggy_code);
          setTestCode(defaultChallenge.test_code);
        }
      })
      .catch(() => {
        setConnError(
          '尚未检测到后端服务，请先运行 python3 03_multi_agent_pr_guardian/backend/app.py (端口 8003)'
        );
      });
  }, [dispatch]);

  /** 切换或重置事故靶场代码 */
  const handleSelectChallenge = (key: string) => {
    const ch = challenges[key];
    if (!ch || running) return;
    setActiveKey(key);
    setBuggyCode(ch.buggy_code);
    setTestCode(ch.test_code);
    setCurrentStage('idle');
    setPipelineSuccess(null);
    setBannerText(`已加载【${ch.name}】，点击下方绿色按钮启动流水线`);
    setPreTestOutput('尚未运行');
    setSecReport('');
    setPerfReport('');
    setFixAttempts([]);
  };

  /** 启动 Multi-Agent 并发审查 + 沙箱回归自愈 SSE 流水线 */
  const handleStartPipeline = async () => {
    if (!buggyCode.trim() || !testCode.trim() || running) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setRunning(true);
    setConnError('');
    setPipelineSuccess(null);
    setCurrentStage('pre_test');
    setBannerText('🧪 正在准备隔离沙箱环境...');
    setPreTestOutput('正在隔离临时目录运行红队 unittest 套件...');
    setSecReport('');
    setPerfReport('');
    setFixAttempts([]);
    setSelectedAttemptIdx(0);

    await api.runPipeline(
      buggyCode,
      testCode,
      {
        onEvent(event, data) {
          switch (event) {
            case 'stage':
              if (data.stage) {
                setCurrentStage(data.stage as PipelineStageKey);
              }
              if (data.title) {
                setBannerText(data.title);
              }
              break;

            case 'test_report':
              if (data.phase === 'before_fix') {
                setPreTestOutput(data.output || '');
              }
              break;

            case 'audit_done':
              setSecReport(data.security_report || '');
              setPerfReport(data.perf_report || '');
              if (data.model) {
                dispatch(setActiveModel(data.model));
              }
              break;

            case 'fix_attempt':
              setFixAttempts((prev) => {
                const next = [...prev, data as FixAttemptPayload];
                setSelectedAttemptIdx(next.length - 1);
                return next;
              });
              break;

            case 'done':
              setCurrentStage('done');
              setPipelineSuccess(Boolean(data.success));
              setBannerText(
                data.success
                  ? `🎉 流水线成功闭环！经过 ${data.attempts} 轮自动修复，全部沙箱单元测试 100% 通过！`
                  : `⚠️ 已达到最大自愈重试轮数 (${data.attempts} 轮)，请结合专家报告人工复核。`
              );
              dispatch(
                recordPipelineResult({
                  success: Boolean(data.success),
                  model: data.model,
                })
              );
              break;
          }
        },
        onError(err) {
          setConnError(`流水线请求失败：${err.message}`);
          setRunning(false);
        },
        onComplete() {
          setRunning(false);
        },
      },
      controller.signal
    );
  };

  /** 当前选中的修复轮次数据 */
  const activeFix: FixAttemptPayload | undefined = fixAttempts[selectedAttemptIdx];

  /** 一键将 Fixer Agent 生成的补丁源码采纳并写回左侧编辑器 */
  const handleApplyPatch = () => {
    if (!activeFix?.fixed_code) return;
    setBuggyCode(activeFix.fixed_code);
    setAppliedToast('✅ 已将修复后的安全代码同步至左侧 target_module.py 编辑器！');
    setTimeout(() => setAppliedToast(''), 3500);
  };

  return (
    <div className={styles.pageWrap}>
      {appliedToast && <div className={styles.toast}>{appliedToast}</div>}

      {/* ==================== 顶部 4 阶段流水线进度条 (Pipeline Stepper) ==================== */}
      <div className={styles.stepperBar}>
        {PIPELINE_STEPS.map((st) => {
          const curOrder = STAGE_ORDER[currentStage];
          const stepOrder = STAGE_ORDER[st.key];
          const isCompleted =
            curOrder > stepOrder || (st.key === 'done' && pipelineSuccess === true);
          const isActive = running && currentStage === st.key;
          return (
            <div
              key={st.key}
              className={`${styles.stepPill} ${isCompleted ? styles.stepDone : ''} ${
                isActive ? styles.stepActive : ''
              }`}
            >
              <span className={styles.stepDot} />
              <span>{st.label}</span>
            </div>
          );
        })}
      </div>

      <div className={styles.mainGrid}>
        {/* ==================== 左栏：靶场切换与可编辑双源码框 ==================== */}
        <div className={styles.colStack}>
          <section className={styles.card}>
            <div className={styles.cardHead}>
              <h3>🎯 选择生产事故代码靶场（支持手动改代码增加难度）</h3>
              <button
                type="button"
                disabled={running || !challenges[activeKey]}
                className={styles.resetBtn}
                onClick={() => handleSelectChallenge(activeKey)}
              >
                ↺ 重置当前靶场
              </button>
            </div>

            <div className={styles.tabGroup}>
              <button
                type="button"
                disabled={running}
                className={`${styles.tabBtn} ${activeKey === 'flash_sale' ? styles.tabActive : ''}`}
                onClick={() => handleSelectChallenge('flash_sale')}
              >
                🔥 靶场 1：秒杀下单服务（SQL注入 + 负数刷钱 + 超卖）
              </button>
              <button
                type="button"
                disabled={running}
                className={`${styles.tabBtn} ${activeKey === 'reconcile' ? styles.tabActive : ''}`}
                onClick={() => handleSelectChallenge('reconcile')}
              >
                💸 靶场 2：财务对账引擎（可变默认参数污染 + 除零崩溃）
              </button>
            </div>

            <div className={styles.editorLabel}>
              <span>📝 待审查修复的业务模块源码 (target_module.py)</span>
              <span>{buggyCode.split('\n').length} lines</span>
            </div>
            <textarea
              className={styles.codeEditor}
              rows={17}
              spellCheck={false}
              value={buggyCode}
              onChange={(e) => setBuggyCode(e.target.value)}
            />

            <div className={styles.editorLabel} style={{ marginTop: 12 }}>
              <span>🧪 隔离沙箱验收单元测试套件 (test_suite.py)</span>
              <span>{testCode.split('\n').length} lines</span>
            </div>
            <textarea
              className={`${styles.codeEditor} ${styles.testEditor}`}
              rows={13}
              spellCheck={false}
              value={testCode}
              onChange={(e) => setTestCode(e.target.value)}
            />

            <div className={styles.runActionRow}>
              <button
                type="button"
                className={styles.runBtn}
                disabled={running || !buggyCode.trim()}
                onClick={handleStartPipeline}
              >
                {running
                  ? '⏳ Multi-Agent 并发审计与自愈闭环运行中...'
                  : '🚀 启动 Multi-Agent 并发审计与自动修复流水线'}
              </button>
              {running && (
                <button
                  type="button"
                  className={styles.stopBtn}
                  onClick={() => {
                    abortRef.current?.abort();
                    setRunning(false);
                  }}
                >
                  ⏹ 中止
                </button>
              )}
            </div>

            {connError && <div className={styles.connError}>{connError}</div>}
          </section>
        </div>

        {/* ==================== 右栏：实时阶段横幅 + 单测终端对比 + 双专家并发报告 + Diff 视图 ==================== */}
        <div className={styles.colStack}>
          <div
            className={`${styles.statusBanner} ${
              pipelineSuccess === true
                ? styles.bannerSuccess
                : pipelineSuccess === false
                ? styles.bannerWarn
                : ''
            }`}
          >
            {bannerText}
          </div>

          <section className={styles.card}>
            <div className={styles.cardHead}>
              <h3>🧪 隔离沙箱 unittest 执行结果对比（修复前 vs 修复后）</h3>
              {fixAttempts.length > 1 && (
                <div className={styles.roundTabs}>
                  {fixAttempts.map((fa, idx) => (
                    <button
                      key={fa.attempt}
                      type="button"
                      className={`${styles.roundBtn} ${
                        selectedAttemptIdx === idx ? styles.roundActive : ''
                      }`}
                      onClick={() => setSelectedAttemptIdx(idx)}
                    >
                      第 {fa.attempt} 轮 {fa.passed ? '✅' : '❌'}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className={styles.dualBoxGrid}>
              <div>
                <div className={styles.termHeaderRed}>❌ 修复前红队单测输出（漏洞复现）</div>
                <pre className={styles.termPreRed}>{preTestOutput}</pre>
              </div>
              <div>
                <div className={styles.termHeaderGreen}>
                  ✅ 修复后回归验证输出
                  {activeFix ? `（第 ${activeFix.attempt} 轮：${activeFix.passed ? 'PASS' : 'FAIL'}）` : ''}
                </div>
                <pre className={styles.termPreGreen}>
                  {activeFix ? activeFix.test_output : '等待 Fixer Agent 生成补丁并执行回归测试...'}
                </pre>
              </div>
            </div>
          </section>

          <section className={styles.card}>
            <h3>🕵️ + ⚡ 双智能体并发会诊报告（后端 asyncio.gather 并行执行）</h3>
            <div className={styles.dualBoxGrid}>
              <div className={styles.agentCard}>
                <div className={styles.agentHeader} style={{ color: '#f87171' }}>
                  🕵️ Security Auditor Agent（安全审计专家）
                </div>
                <AgentMarkdown
                  content={secReport}
                  placeholder={running ? '🕵️ 正在并发扫描注入与越权逻辑漏洞...' : '等待启动审计...'}
                />
              </div>
              <div className={styles.agentCard}>
                <div className={styles.agentHeader} style={{ color: '#fbbf24' }}>
                  ⚡ Reliability & Performance Agent（架构可靠性专家）
                </div>
                <AgentMarkdown
                  content={perfReport}
                  placeholder={running ? '⚡ 正在并发排查超卖、除零与状态污染...' : '等待启动审计...'}
                />
              </div>
            </div>
          </section>

          <section className={styles.card}>
            <h3>🔀 自动生成的安全补丁对比（Fixer Agent 产出）</h3>
            <DiffViewer
              diffText={activeFix?.diff || ''}
              fixedCode={activeFix?.fixed_code || ''}
              onApplyPatch={activeFix?.fixed_code ? handleApplyPatch : undefined}
            />
          </section>
        </div>
      </div>
    </div>
  );
};

export default Home;
