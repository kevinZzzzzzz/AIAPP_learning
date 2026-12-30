import React from 'react';

interface Props {
  content: string;
  streaming?: boolean;
  onSelectDoc?: (docId: string) => void;
}

/**
 * 支持可点击 `[DOC-xx]` 制度溯源角标、粗体与行内代码的流式 Markdown 渲染组件
 */
function renderInline(text: string, onSelectDoc?: (docId: string) => void): React.ReactNode[] {
  const parts = text.split(/(\[DOC-\d+\]|\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((tok, idx) => {
    const docMatch = tok.match(/^\[(DOC-\d+)\]$/);
    if (docMatch) {
      const docId = docMatch[1];
      return (
        <span
          key={idx}
          onClick={() => onSelectDoc?.(docId)}
          title={`点击高亮定位知识库原文 ${docId}`}
          style={{
            cursor: 'pointer',
            display: 'inline-block',
            margin: '0 3px',
            padding: '1px 7px',
            borderRadius: 999,
            fontSize: 12,
            fontWeight: 600,
            background: 'rgba(167, 139, 250, 0.22)',
            border: '1px solid rgba(167, 139, 250, 0.55)',
            color: '#ddd6fe',
          }}
        >
          📚 {docId}
        </span>
      );
    }
    if (tok.startsWith('**') && tok.endsWith('**')) {
      return (
        <strong key={idx} style={{ color: '#fff', fontWeight: 600 }}>
          {tok.slice(2, -2)}
        </strong>
      );
    }
    if (tok.startsWith('`') && tok.endsWith('`')) {
      const inner = tok.slice(1, -1);
      const innerDoc = inner.match(/^\[(DOC-\d+)\]$/);
      if (innerDoc) {
        const docId = innerDoc[1];
        return (
          <span
            key={idx}
            onClick={() => onSelectDoc?.(docId)}
            style={{
              cursor: 'pointer',
              display: 'inline-block',
              margin: '0 3px',
              padding: '1px 7px',
              borderRadius: 999,
              fontSize: 12,
              fontWeight: 600,
              background: 'rgba(167, 139, 250, 0.22)',
              border: '1px solid rgba(167, 139, 250, 0.55)',
              color: '#ddd6fe',
            }}
          >
            📚 {docId}
          </span>
        );
      }
      return (
        <code
          key={idx}
          style={{
            background: '#070b15',
            color: '#67e8f9',
            padding: '1px 6px',
            borderRadius: 4,
            fontSize: '0.9em',
            overflowWrap: 'anywhere',
            wordBreak: 'break-word',
          }}
        >
          {inner}
        </code>
      );
    }
    return <React.Fragment key={idx}>{tok}</React.Fragment>;
  });
}

const MarkdownWithCitations: React.FC<Props> = ({ content, streaming, onSelectDoc }) => {
  if (!content) {
    return (
      <div style={{ color: '#93a4cc', fontSize: 13.5 }}>
        等待 Supervisor 调度各专职 Agent 完成后合成首席执行官决策简报...
      </div>
    );
  }

  return (
    <div
      style={{
        lineHeight: 1.78,
        fontSize: 13.8,
        color: '#e8eeff',
        minWidth: 0,
        maxWidth: '100%',
        overflowWrap: 'anywhere',
        wordBreak: 'break-word',
      }}
    >
      {content.split('\n').map((raw, idx) => {
        const line = raw.trim();
        if (!line) return <div key={idx} style={{ height: 7 }} />;
        if (line.startsWith('### ')) {
          return (
            <h4 key={idx} style={{ color: '#38bdf8', fontSize: 15, margin: '8px 0 6px' }}>
              {renderInline(line.slice(4), onSelectDoc)}
            </h4>
          );
        }
        if (line.startsWith('## ')) {
          return (
            <h3 key={idx} style={{ color: '#60a5fa', fontSize: 16, margin: '10px 0 6px' }}>
              {renderInline(line.slice(3), onSelectDoc)}
            </h3>
          );
        }
        if (line.startsWith('- ') || line.startsWith('* ')) {
          return (
            <div key={idx} style={{ display: 'flex', gap: 8, marginBottom: 5 }}>
              <span style={{ color: '#22d3ee' }}>•</span>
              <span>{renderInline(line.slice(2), onSelectDoc)}</span>
            </div>
          );
        }
        const numMatch = line.match(/^(\d+)\.\s+(.*)$/);
        if (numMatch) {
          return (
            <div key={idx} style={{ display: 'flex', gap: 8, marginBottom: 6 }}>
              <span style={{ color: '#4f8cff', fontWeight: 700 }}>{numMatch[1]}.</span>
              <span>{renderInline(numMatch[2], onSelectDoc)}</span>
            </div>
          );
        }
        return (
          <p key={idx} style={{ marginBottom: 6 }}>
            {renderInline(raw, onSelectDoc)}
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

export default MarkdownWithCitations;

