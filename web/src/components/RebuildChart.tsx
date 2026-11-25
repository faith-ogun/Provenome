import type { Seed } from '../api';

type Ref = { label: string; value: number; color: string };

/** Score after each epoch, one line per seed, against values printed in the paper. Drawn to one scale. */
export function RebuildChart({ seeds, refs, compact }: { seeds: Seed[]; refs: Ref[]; compact?: boolean }) {
  const W = compact ? 420 : 640;
  const H = compact ? 280 : 320;
  const fs = compact ? 16 : 15;
  const P = { l: 44, r: 12, t: 16, b: 48 };
  const epochs = Math.max(...seeds.map((s) => s.acc.length));
  const all = [...seeds.flatMap((s) => s.acc), ...refs.map((r) => r.value)];
  const range = Math.max(...all) - Math.min(...all);
  const step = range > 8 ? 2 : range > 3 ? 1 : 0.5;
  const lo = Math.floor((Math.min(...all) - step / 2) / step) * step;
  const hi = Math.ceil((Math.max(...all) + step / 2) / step) * step;
  const ticks: number[] = [];
  for (let t = lo; t <= hi + 1e-9; t += step) ticks.push(Math.round(t * 10) / 10);
  const x = (e: number) => P.l + ((e - 1) * (W - P.l - P.r)) / Math.max(1, epochs - 1);
  const y = (v: number) => P.t + ((hi - v) * (H - P.t - P.b)) / (hi - lo);
  const sorted = [...refs].sort((a, b) => b.value - a.value);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Score after each epoch for each seed, against the values printed in the paper">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} stroke="var(--line)" />
          <text x={P.l - 8} y={y(t) + 5} textAnchor="end" fontSize={fs} fill="var(--faint)">{t}</text>
        </g>
      ))}
      {Array.from({ length: epochs }, (_, i) => i + 1).map((e) => (
        <text key={e} x={x(e)} y={H - P.b + 22} textAnchor="middle" fontSize={fs} fill="var(--faint)">{e}</text>
      ))}
      <text x={(P.l + W - P.r) / 2} y={H - 6} textAnchor="middle" fontSize={fs} fill="var(--muted)">Epoch</text>
      {sorted.map((r, i) => {
        const prev = sorted[i - 1];
        const below = prev && Math.abs(y(r.value) - y(prev.value)) < 22;
        return (
          <g key={r.label}>
            <line x1={P.l} x2={W - P.r} y1={y(r.value)} y2={y(r.value)} stroke={r.color} strokeWidth={2} strokeDasharray="7 5" />
            <text x={W - P.r - 2} y={below ? y(r.value) + 20 : y(r.value) - 8} textAnchor="end" fontSize={fs} fontWeight={700} fill={r.color}>{r.label}</text>
          </g>
        );
      })}
      {seeds.map((s) => (
        <polyline key={s.seed} fill="none" stroke="var(--orange)" strokeOpacity={0.5} strokeWidth={2} strokeLinejoin="round"
          points={s.acc.map((v, i) => `${x(i + 1)},${y(v)}`).join(' ')} />
      ))}
      {seeds.map((s) => {
        const bi = s.acc.indexOf(Math.max(...s.acc));
        const last = s.acc.length - 1;
        return (
          <g key={s.seed}>
            <circle cx={x(last + 1)} cy={y(s.acc[last])} r={4} fill="var(--navy)" />
            <circle cx={x(bi + 1)} cy={y(s.acc[bi])} r={6.5} fill="var(--orange)" stroke="#fff" strokeWidth={2} />
          </g>
        );
      })}
    </svg>
  );
}

export function ChartLegend() {
  return (
    <div className="legend">
      <span><i style={{ background: 'var(--orange)', opacity: 0.5 }} />One line per seed</span>
      <span><i style={{ background: 'var(--orange)' }} />Best epoch, the one the code keeps</span>
      <span><i style={{ background: 'var(--navy)' }} />Last epoch</span>
      <span><i className="dash" style={{ borderColor: 'var(--navy)' }} />Printed in the paper</span>
    </div>
  );
}
