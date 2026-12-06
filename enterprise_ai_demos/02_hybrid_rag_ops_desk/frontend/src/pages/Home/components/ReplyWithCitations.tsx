import React from 'react';

interface ReplyWithCitationsProps {
  /** 流式累积的客服回复正文 */
  text: string;
  /** 是否正在流式输出 */
  streaming?: boolean;
  /** 点击 [SOP-01#P2] 引用角标时触发定位与高亮 */
  onClickCitation?: (chunkId: string) => void;
}

/**
 * 交互式引用溯源渲染器
 * - 自动识别回复中的 `[SOP-01#P2]` 或 `` `[SOP-01#P2]` `` 角标并渲染为可点击徽章
 * - 同时支持 **加粗** 与 `行内代码` 渲染
 */
const ReplyWithCitations: React.FC<ReplyWithCitationsProps> = ({
  text,
  streaming,
  onClickCitation,
}) => {
  if (!text) {
    return (
      <div style={{ color: '#9ca3af', fontSize: 13.5 }}>
        等待客户发起咨询，Agent 将检索 SOP 政策并在关键依据处标注可点击的 [SOP#] 溯源角标...
      </div>
    );
  }

  // 切分 `[SOP-xxx]` 角标、**粗体** 与 `代码`
  const tokens = text.split(/(`?\[SOP-[A-Za-z0-9-#]+\]`?|\*\*[^*]+\*\*|`[^`]+`)/g);

  return (
    <div style={{ whiteSpace: 'pre-wrap', lineHeight: 1.78, fontSize: 14, color: '#f3f4f6' }}>
      {tokens.map((tok, idx) => {
        // 匹配引用角标（兼容模型可能在外层套反引号的情况）
        const sopMatch = tok.match(/^`?\[(SOP-[A-Za-z0-9-#]+)\]`?$/);
        if (sopMatch) {
          const chunkId = sopMatch[1];
          return (
            <button
              key={idx}
              type="button"
              title={`点击定位右侧知识库原文切片 ${chunkId}`}
              onClick={() => onClickCitation?.(chunkId)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 3,
                margin: '0 3px',
                padding: '1px 8px',
                borderRadius: 99,
                border: '1px solid rgba(6, 182, 212, 0.55)',
                background: 'rgba(6, 182, 212, 0.16)',
                color: '#67e8f9',
                fontSize: 12,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              📄 {chunkId}
            </button>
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
          return (
            <code
              key={idx}
              style={{
                background: '#1f2937',
                color: '#c4b5fd',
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
      })}

      {streaming && (
        <span
          style={{
            display: 'inline-block',
            width: 8,
            height: 15,
            marginLeft: 4,
            background: '#a78bfa',
            verticalAlign: 'middle',
          }}
        />
      )}
    </div>
  );
};

export default ReplyWithCitations;
