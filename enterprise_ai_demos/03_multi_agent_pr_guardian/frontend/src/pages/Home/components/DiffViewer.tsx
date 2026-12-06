import React, { useState } from 'react';

interface DiffViewerProps {
  /** 后端 difflib.unified_diff 生成的标准 Git 补丁字符串 */
  diffText: string;
  /** 修复后的完整 Python 源代码 */
  fixedCode: string;
  /** 一键将修复后的代码写回左侧代码编辑器 */
  onApplyPatch?: () => void;
}

/**
 * Git Unified Diff & 修复后完整源码双视图切换组件
 * - 对 `+` 新增行渲染翠绿色高亮，对 `-` 删除行渲染珊瑚红高亮，对 `@@` Hunk 头渲染青色高亮
 */
const DiffViewer: React.FC<DiffViewerProps> = ({ diffText, fixedCode, onApplyPatch }) => {
  const [tab, setTab] = useState<'diff' | 'full'>('diff');
  const [copied, setCopied] = useState<boolean>(false);

  if (!diffText && !fixedCode) {
    return (
      <pre
        style={{
          margin: 0,
          padding: 14,
          background: '#070a10',
          borderRadius: 8,
          border: '1px solid #2c3854',
          color: '#9ca3af',
          fontSize: 12.5,
        }}
      >
        等待 Fixer Agent 生成修复补丁...
      </pre>
    );
  }

  const handleCopy = () => {
    navigator.clipboard?.writeText(fixedCode);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div>
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: 8,
          flexWrap: 'wrap',
          gap: 8,
        }}
      >
        <div style={{ display: 'flex', gap: 6 }}>
          <button
            type="button"
            onClick={() => setTab('diff')}
            style={{
              padding: '4px 11px',
              borderRadius: 6,
              border: '1px solid',
              borderColor: tab === 'diff' ? '#3b82f6' : '#2c3854',
              background: tab === 'diff' ? 'rgba(59,130,246,0.18)' : '#1a2234',
              color: tab === 'diff' ? '#93c5fd' : '#9ca3af',
              fontSize: 12,
              cursor: 'pointer',
            }}
          >
            🔀 Git Unified Diff
          </button>
          <button
            type="button"
            onClick={() => setTab('full')}
            style={{
              padding: '4px 11px',
              borderRadius: 6,
              border: '1px solid',
              borderColor: tab === 'full' ? '#3b82f6' : '#2c3854',
              background: tab === 'full' ? 'rgba(59,130,246,0.18)' : '#1a2234',
              color: tab === 'full' ? '#93c5fd' : '#9ca3af',
              fontSize: 12,
              cursor: 'pointer',
            }}
          >
            📄 修复后完整源码
          </button>
        </div>

        <div style={{ display: 'flex', gap: 8 }}>
          <button
            type="button"
            onClick={handleCopy}
            style={{
              padding: '4px 11px',
              borderRadius: 6,
              border: '1px solid #2c3854',
              background: '#1a2234',
              color: '#e5e7eb',
              fontSize: 12,
              cursor: 'pointer',
            }}
          >
            {copied ? '✅ 已复制' : '📋 复制修复源码'}
          </button>
          {onApplyPatch && (
            <button
              type="button"
              onClick={onApplyPatch}
              style={{
                padding: '4px 12px',
                borderRadius: 6,
                border: '1px solid rgba(16, 185, 129, 0.5)',
                background: 'rgba(16, 185, 129, 0.18)',
                color: '#6ee7b7',
                fontSize: 12,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              ✨ 一键采纳补丁至左侧编辑器
            </button>
          )}
        </div>
      </div>

      <pre
        style={{
          margin: 0,
          padding: 13,
          maxHeight: 360,
          overflow: 'auto',
          background: '#070a10',
          borderRadius: 8,
          border: '1px solid #2c3854',
          fontFamily: "'SFMono-Regular', Consolas, Menlo, monospace",
          fontSize: 12,
          lineHeight: 1.58,
          whiteSpace: 'pre-wrap',
        }}
      >
        {tab === 'full'
          ? fixedCode
          : (diffText || '代码无差异').split('\n').map((line, i) => {
              let color = '#d1d5db';
              let bg = 'transparent';
              if (line.startsWith('+') && !line.startsWith('+++')) {
                color = '#34d399';
                bg = 'rgba(16, 185, 129, 0.1)';
              } else if (line.startsWith('-') && !line.startsWith('---')) {
                color = '#f87171';
                bg = 'rgba(239, 68, 68, 0.1)';
              } else if (line.startsWith('@@')) {
                color = '#38bdf8';
              }
              return (
                <div key={i} style={{ color, background: bg, padding: '0 4px' }}>
                  {line}
                </div>
              );
            })}
      </pre>
    </div>
  );
};

export default DiffViewer;
