import React, { useEffect, useRef } from 'react';
import type { ChartSpec, ChartType } from '@/type/common';

interface ChartCanvasProps {
  spec: ChartSpec;
  rows: Record<string, string | number | null>[];
  overrideType?: ChartType | null;
}

const PALETTE = ['#4f8cff', '#22d3ee', '#a78bfa', '#10b981', '#f59e0b', '#f472b6'];

const ChartCanvas: React.FC<ChartCanvasProps> = ({ spec, rows, overrideType }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const activeType = overrideType || spec.type;

  useEffect(() => {
    if (activeType === 'table' || !canvasRef.current || !rows.length) return;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const width = canvas.clientWidth || 640;
    const height = 250;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, width, height);

    const items = rows.slice(0, 10).map((r) => ({
      label: String(r[spec.x_key] ?? ''),
      val: Number(r[spec.y_key] ?? 0) || 0,
    }));
    const maxVal = Math.max(...items.map((i) => i.val), 1);

    if (activeType === 'donut') {
      const total = items.reduce((acc, cur) => acc + Math.max(cur.val, 0), 0) || 1;
      const cx = width * 0.34;
      const cy = height * 0.52;
      const radius = Math.min(width, height) * 0.34;
      let startAngle = -Math.PI / 2;

      items.forEach((it, idx) => {
        const slice = (Math.max(it.val, 0) / total) * Math.PI * 2;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.arc(cx, cy, radius, startAngle, startAngle + slice);
        ctx.closePath();
        ctx.fillStyle = PALETTE[idx % PALETTE.length];
        ctx.fill();
        startAngle += slice;
      });

      ctx.beginPath();
      ctx.arc(cx, cy, radius * 0.56, 0, Math.PI * 2);
      ctx.fillStyle = '#121a30';
      ctx.fill();

      items.slice(0, 6).forEach((it, idx) => {
        const ly = 36 + idx * 30;
        const lx = width * 0.62;
        const pct = ((it.val / total) * 100).toFixed(1);
        ctx.fillStyle = PALETTE[idx % PALETTE.length];
        ctx.fillRect(lx, ly - 9, 12, 12);
        ctx.fillStyle = '#e8eeff';
        ctx.font = '12px sans-serif';
        ctx.fillText(`${it.label.slice(0, 12)} (${pct}%)`, lx + 18, ly + 1);
      });
      return;
    }

    const padLeft = 56;
    const padRight = 24;
    const padTop = 26;
    const padBottom = 42;
    const plotW = width - padLeft - padRight;
    const plotH = height - padTop - padBottom;

    // 绘制网格线
    ctx.strokeStyle = 'rgba(147, 164, 204, 0.14)';
    ctx.lineWidth = 1;
    for (let g = 0; g <= 4; g++) {
      const gy = padTop + (plotH * g) / 4;
      ctx.beginPath();
      ctx.moveTo(padLeft, gy);
      ctx.lineTo(width - padRight, gy);
      ctx.stroke();

      const tickVal = Math.round(maxVal * (1 - g / 4));
      ctx.fillStyle = '#93a4cc';
      ctx.font = '11px sans-serif';
      ctx.textAlign = 'right';
      ctx.fillText(String(tickVal), padLeft - 8, gy + 4);
    }

    if (activeType === 'line') {
      const stepX = items.length > 1 ? plotW / (items.length - 1) : plotW;
      ctx.beginPath();
      items.forEach((it, idx) => {
        const px = padLeft + idx * stepX;
        const py = padTop + plotH - (it.val / maxVal) * plotH;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.strokeStyle = '#22d3ee';
      ctx.lineWidth = 2.5;
      ctx.stroke();

      items.forEach((it, idx) => {
        const px = padLeft + idx * stepX;
        const py = padTop + plotH - (it.val / maxVal) * plotH;
        ctx.beginPath();
        ctx.arc(px, py, 4, 0, Math.PI * 2);
        ctx.fillStyle = '#4f8cff';
        ctx.fill();

        ctx.fillStyle = '#cbd5e1';
        ctx.font = '11px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(it.label.slice(0, 8), px, height - 14);
      });
    } else {
      const slotW = plotW / Math.max(items.length, 1);
      const barW = Math.min(42, slotW * 0.56);
      items.forEach((it, idx) => {
        const bh = (it.val / maxVal) * plotH;
        const bx = padLeft + idx * slotW + (slotW - barW) / 2;
        const by = padTop + plotH - bh;

        const grad = ctx.createLinearGradient(0, by, 0, padTop + plotH);
        grad.addColorStop(0, PALETTE[idx % PALETTE.length]);
        grad.addColorStop(1, 'rgba(79, 140, 255, 0.25)');
        ctx.fillStyle = grad;
        ctx.fillRect(bx, by, barW, bh);

        ctx.fillStyle = '#e8eeff';
        ctx.font = '11px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(String(it.val), bx + barW / 2, by - 6);

        ctx.fillStyle = '#93a4cc';
        ctx.fillText(it.label.slice(0, 9), bx + barW / 2, height - 14);
      });
    }
  }, [spec, rows, activeType]);

  if (activeType === 'table') {
    const cols = rows.length ? Object.keys(rows[0]) : [];
    return (
      <div style={{ overflowX: 'auto', maxHeight: 250 }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5 }}>
          <thead>
            <tr>
              {cols.map((c) => (
                <th key={c} style={{ textAlign: 'left', padding: '7px 10px', borderBottom: '1px solid #26355d', color: '#93a4cc' }}>
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 12).map((r, i) => (
              <tr key={i} style={{ borderBottom: '1px solid rgba(38,53,93,0.45)' }}>
                {cols.map((c) => (
                  <td key={c} style={{ padding: '7px 10px' }}>
                    {String(r[c] ?? '')}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  return <canvas ref={canvasRef} style={{ width: '100%', height: 250, display: 'block' }} />;
};

export default ChartCanvas;

