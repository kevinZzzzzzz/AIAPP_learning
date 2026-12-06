import React from 'react';

interface MarkdownViewProps {
  /** 流式累积的 Markdown 文本 */
  content: string;
  /** 是否仍在流式输出中（展示闪烁光标） */
  streaming?: boolean;
}

/**
 * 解析单行内的粗体 (**text**) 与行内代码 (`code`)
 */
function renderInline(text: string): React.ReactNode[] {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((tok, idx) => {
    if (tok.startsWith('**') && tok.endsWith('**')) {
      return (
        <strong key={idx} style={{ color: '#fff', fontWeight: 600 }}>
          {tok.slice(2, -2)}
        </strong>
      );
    }
    if (tok.startsWith('`') && tok.endsWith('`')) {
      return (
        <code
          key={idx}
          style={{
            background: '#090e1c',
            color: '#67e8f9',
            padding: '1px 6px',
            borderRadius: 4,
            fontSize: '0.9em',
          }}
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{tok}</React.Fragment>;
  });
}

/**
 * 轻量级流式 Markdown 渲染组件（针对商业分析简报的标题、要点列表、加粗数字高亮优化）
 */
const MarkdownView: React.FC<MarkdownViewProps> = ({ content, streaming }) => {
  if (!content) {
    return <div style={{ color: '#93a4cc', fontSize: 13.5 }}>等待生成 AI 首席分析师归因简报...</div>;
  }

  const lines = content.split('\n');

  return (
    <div style={{ lineHeight: 1.75, fontSize: 14, color: '#e8eeff' }}>
      {lines.map((rawLine, idx) => {
        const line = rawLine.trim();
        if (!line) {
          return <div key={idx} style={{ height: 8 }} />;
        }
        if (line.startsWith('### ')) {
          return (
            <h4 key={idx} style={{ color: '#38bdf8', fontSize: 15, margin: '10px 0 6px' }}>
              {renderInline(line.slice(4))}
            </h4>
          );
        }
        if (line.startsWith('## ')) {
          return (
            <h3 key={idx} style={{ color: '#60a5fa', fontSize: 16, margin: '12px 0 6px' }}>
              {renderInline(line.slice(3))}
            </h3>
          );
        }
        if (line.startsWith('- ') || line.startsWith('* ')) {
          return (
            <div key={idx} style={{ display: 'flex', gap: 8, marginBottom: 4, paddingLeft: 4 }}>
              <span style={{ color: '#22d3ee' }}>•</span>
              <span>{renderInline(line.slice(2))}</span>
            </div>
          );
        }
        const orderedMatch = line.match(/^(\d+)\.\s+(.*)$/);
        if (orderedMatch) {
          return (
            <div key={idx} style={{ display: 'flex', gap: 8, marginBottom: 4, paddingLeft: 4 }}>
              <span style={{ color: '#4f8cff', fontWeight: 600 }}>{orderedMatch[1]}.</span>
              <span>{renderInline(orderedMatch[2])}</span>
            </div>
          );
        }
        return (
          <p key={idx} style={{ marginBottom: 6 }}>
            {renderInline(rawLine)}
          </p>
        );
      })}
      {streaming && (
        <span
          style={{
            display: 'inline-block',
            width: 8,
            height: 15,
            marginLeft: 4,
            background: '#22d3ee',
            verticalAlign: 'middle',
          }}
        />
      )}
    </div>
  );
};

export default MarkdownView;
