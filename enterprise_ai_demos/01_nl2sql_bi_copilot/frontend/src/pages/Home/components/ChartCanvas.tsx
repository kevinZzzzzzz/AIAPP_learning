import React, { useEffect, useRef } from 'react';
import type { ChartSpec, ChartType } from '@/type/common';

interface ChartCanvasProps {
  /** 后端返回的图表规格 */
  chart: ChartSpec | null;
  /** SQL 查询结果数据集 */
  rows: Record<string, string | number | null>[];
  /** 用户在前端手动覆盖的图表类型（为空则使用 AI 推荐类型） */
  overrideType?: ChartType | null;
}

const PALETTE = [
  '#4f8cff',
  '#22d3ee',
  '#10b981',
  '#f59e0b',
  '#a855f7',
  '#ec4899',
  '#38bdf8',
  '#34d399',
];

/**
 * 零外部图表库依赖的高清（Retina DPR 适配）HTML5 Canvas 动态图表组件
 * 支持：柱状图 (bar)、趋势折线图 (line)、环形占比图 (donut)
 */
const ChartCanvas: React.FC<ChartCanvasProps> = ({ chart, rows, overrideType }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    // 适配高分屏（Retina devicePixelRatio），消除 Canvas 文字与线条模糊
    const dpr = window.devicePixelRatio || 1;
    const logicalWidth = canvas.clientWidth || 860;
    const logicalHeight = 300;
    canvas.width = logicalWidth * dpr;
    canvas.height = logicalHeight * dpr;
    ctx.scale(dpr, dpr);

    ctx.clearRect(0, 0, logicalWidth, logicalHeight);

    if (!chart || !rows.length) {
      ctx.fillStyle = '#64748b';
      ctx.font = '13px -apple-system, BlinkMacSystemFont, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(
        '等待发起提问，Agent 将根据数据特征自动选择折线图 / 柱状图 / 环形图...',
        logicalWidth / 2,
        logicalHeight / 2
      );
      return;
    }

    const activeType: ChartType = overrideType || chart.type || 'bar';
    const topRows = rows.slice(0, 10);
    const labels = topRows.map((r) => String(r[chart.x_key] ?? Object.values(r)[0] ?? ''));
    const values = topRows.map((r) => {
      const raw = r[chart.y_key] ?? Object.values(r)[1] ?? 0;
      const num = Number(raw);
      return Number.isFinite(num) ? num : 0;
    });
    const maxVal = Math.max(...values, 1);

    // 1. 绘制环形占比图 (Donut Chart)
    if (activeType === 'donut') {
      const total = values.reduce((acc, v) => acc + Math.max(v, 0), 0) || 1;
      let startAngle = -Math.PI / 2;
      const cx = Math.min(230, logicalWidth * 0.3);
      const cy = logicalHeight / 2;
      const outerR = 104;
      const innerR = 56;

      values.forEach((val, idx) => {
        const sliceAngle = (Math.max(val, 0) / total) * Math.PI * 2;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.arc(cx, cy, outerR, startAngle, startAngle + sliceAngle);
        ctx.closePath();
        ctx.fillStyle = PALETTE[idx % PALETTE.length];
        ctx.fill();
        startAngle += sliceAngle;
      });

      // 挖空中心并展示总计指标
      ctx.beginPath();
      ctx.arc(cx, cy, innerR, 0, Math.PI * 2);
      ctx.fillStyle = '#0d1428';
      ctx.fill();

      ctx.fillStyle = '#93a4cc';
      ctx.font = '11px sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('总计', cx, cy - 6);
      ctx.fillStyle = '#e8eeff';
      ctx.font = 'bold 13px sans-serif';
      ctx.fillText(Math.round(total).toLocaleString(), cx, cy + 14);

      // 右侧图例列表
      ctx.textAlign = 'left';
      const legendX = cx + outerR + 48;
      labels.forEach((label, idx) => {
        const y = 46 + idx * 27;
        if (y > logicalHeight - 16) return;
        ctx.fillStyle = PALETTE[idx % PALETTE.length];
        ctx.fillRect(legendX, y - 10, 12, 12);
        ctx.fillStyle = '#e8eeff';
        ctx.font = '12.5px sans-serif';
        const pct = ((Math.max(values[idx], 0) / total) * 100).toFixed(1);
        ctx.fillText(`${label}: ${values[idx].toLocaleString()} (${pct}%)`, legendX + 20, y);
      });
      return;
    }

    // 2. 绘制直角坐标系网格与纵轴刻度（折线图 & 柱状图共用）
    const padL = 82;
    const padR = 36;
    const padT = 36;
    const padB = 46;
    const plotW = logicalWidth - padL - padR;
    const plotH = logicalHeight - padT - padB;

    ctx.strokeStyle = '#243156';
    ctx.lineWidth = 1;
    ctx.textAlign = 'right';
    for (let g = 0; g <= 4; g++) {
      const gy = padT + (plotH * g) / 4;
      ctx.beginPath();
      ctx.moveTo(padL, gy);
      ctx.lineTo(logicalWidth - padR, gy);
      ctx.stroke();

      ctx.fillStyle = '#93a4cc';
      ctx.font = '11px sans-serif';
      const tickVal = Math.round(maxVal * (1 - g / 4));
      ctx.fillText(tickVal.toLocaleString(), padL - 10, gy + 4);
    }

    // 3. 趋势折线图 (Line Chart + 渐变面积填充)
    if (activeType === 'line') {
      const stepX = labels.length > 1 ? plotW / (labels.length - 1) : plotW / 2;

      // 渐变面积填充
      const gradient = ctx.createLinearGradient(0, padT, 0, padT + plotH);
      gradient.addColorStop(0, 'rgba(34, 211, 238, 0.28)');
      gradient.addColorStop(1, 'rgba(34, 211, 238, 0.01)');

      ctx.beginPath();
      values.forEach((v, i) => {
        const x = padL + i * stepX;
        const y = padT + plotH - (v / maxVal) * plotH;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      if (values.length > 1) {
        ctx.lineTo(padL + (values.length - 1) * stepX, padT + plotH);
        ctx.lineTo(padL, padT + plotH);
        ctx.closePath();
        ctx.fillStyle = gradient;
        ctx.fill();
      }

      // 折线主干
      ctx.beginPath();
      ctx.strokeStyle = '#22d3ee';
      ctx.lineWidth = 3;
      values.forEach((v, i) => {
        const x = padL + i * stepX;
        const y = padT + plotH - (v / maxVal) * plotH;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();

      // 数据圆点与数值标注
      ctx.textAlign = 'center';
      values.forEach((v, i) => {
        const x = padL + i * stepX;
        const y = padT + plotH - (v / maxVal) * plotH;
        ctx.beginPath();
        ctx.arc(x, y, 5, 0, Math.PI * 2);
        ctx.fillStyle = '#4f8cff';
        ctx.fill();
        ctx.strokeStyle = '#e8eeff';
        ctx.lineWidth = 1.5;
        ctx.stroke();

        ctx.fillStyle = '#e8eeff';
        ctx.font = '11.5px sans-serif';
        ctx.fillText(v.toLocaleString(), x, y - 10);

        ctx.fillStyle = '#93a4cc';
        ctx.fillText(labels[i].slice(0, 10), x, logicalHeight - 16);
      });
      return;
    }

    // 4. 默认：柱状对比图 (Bar Chart)
    const gap = plotW / labels.length;
    const barW = Math.min(54, gap * 0.56);
    ctx.textAlign = 'center';

    values.forEach((v, i) => {
      const x = padL + i * gap + (gap - barW) / 2;
      const barH = Math.max((v / maxVal) * plotH, 2);
      const y = padT + plotH - barH;

      ctx.fillStyle = PALETTE[i % PALETTE.length];
      ctx.beginPath();
      ctx.roundRect(x, y, barW, barH, [6, 6, 0, 0]);
      ctx.fill();

      ctx.fillStyle = '#e8eeff';
      ctx.font = '11px sans-serif';
      ctx.fillText(v.toLocaleString(), x + barW / 2, y - 7);

      ctx.fillStyle = '#93a4cc';
      ctx.fillText(labels[i].slice(0, 9), x + barW / 2, logicalHeight - 16);
    });
  }, [chart, rows, overrideType]);

  return (
    <canvas
      ref={canvasRef}
      style={{
        width: '100%',
        height: '300px',
        background: '#0d1428',
        borderRadius: '10px',
        display: 'block',
      }}
    />
  );
};

export default ChartCanvas;
