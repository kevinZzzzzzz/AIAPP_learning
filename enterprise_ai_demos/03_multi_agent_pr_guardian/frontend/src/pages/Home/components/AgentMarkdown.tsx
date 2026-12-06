import React from 'react';

interface AgentMarkdownProps {
  content: string;
  placeholder: string;
}

/**
 * 专家诊断报告轻量级格式化组件（高亮加粗风险等级与行内代码标识符）
 */
const AgentMarkdown: React.FC<AgentMarkdownProps> = ({ content, placeholder }) => {
  if (!content) {
    return <div style={{ color: '#9ca3af', fontSize: 12.5 }}>{placeholder}</div>;
  }

  const renderInline = (line: string) => {
    const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    return parts.map((p, idx) => {
      if (p.startsWith('**') && p.endsWith('**')) {
        return (
          <strong key={idx} style={{ color: '#fff', fontWeight: 600 }}>
            {p.slice(2, -2)}
          </strong>
        );
      }
      if (p.startsWith('`') && p.endsWith('`')) {
        return (
          <code
            key={idx}
            style={{
              background: '#070a10',
              color: '#93c5fd',
              padding: '1px 5px',
              borderRadius: 4,
              fontSize: '0.9em',
            }}
          >
            {p.slice(1, -1)}
          </code>
        );
      }
      return <React.Fragment key={idx}>{p}</React.Fragment>;
    });
  };

  return (
    <div style={{ fontSize: 12.8, lineHeight: 1.65, color: '#e5e7eb', whiteSpace: 'pre-wrap' }}>
      {content.split('\n').map((line, i) => (
        <div key={i} style={{ marginBottom: line.trim() ? 5 : 4 }}>
          {renderInline(line)}
        </div>
      ))}
    </div>
  );
};

export default AgentMarkdown;
