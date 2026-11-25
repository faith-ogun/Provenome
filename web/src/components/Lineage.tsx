import { Fragment } from 'react';
import { ArrowRight, FileText, Laptop, EyeOff } from 'lucide-react';
import { day, fmt, signed, type NumberDetail, type Version } from '../api';

/** The life of one number: its value in every version, any hidden draft, and any rebuild. */
export function Lineage({ d, versions, at, compact }: { d: NumberDetail; versions: Version[]; at: string | null; compact?: boolean }) {
  const atIdx = versions.findIndex((v) => v.name === at);
  const cards: JSX.Element[] = [];
  let prev: number | null = null;
  versions.forEach((v, i) => {
    const val = d.values.find((x) => x.version === v.name);
    const draft = d.drafts.find((x) => x.version === v.name);
    const future = atIdx >= 0 && i > atIdx;
    const change = val?.value != null && prev != null ? Math.round((val.value - prev) * 1000) / 1000 : null;
    if (i > 0) {
      cards.push(
        <div className="lin-arrow" aria-hidden="true" key={`a${v.name}`}>
          <ArrowRight />
          {!future && change != null && <span className={`chip ${change ? 'moved' : 'ok'}`}>{change ? signed(change) : 'same'}</span>}
        </div>,
      );
    }
    const failing = d.checks.some((c) => c.version === v.name && c.severity === 'fail' && c.kind === 'margin');
    cards.push(
      <div key={v.name} className={`lin-card${future ? ' future' : ''}${failing ? ' flagged' : ''}`}>
        <span className="who"><FileText />Paper {v.name}</span>
        <span className="val">{future ? '?' : val ? val.text || fmt(val.value) : '–'}</span>
        <span className="when">{future ? `Not published until ${day(v.date)}` : val ? day(v.date) : `Not in ${v.name}`}</span>
        {!future && draft && (
          <span className="draft-line"><EyeOff size={15} />Hidden draft: <b>{draft.text || fmt(draft.value)}</b></span>
        )}
      </div>,
    );
    if (val?.value != null) prev = val.value;
  });
  const rb = d.rebuild?.rebuild;
  return (
    <div className="lineage" style={{ gridTemplateColumns: compact ? undefined : undefined }}>
      {cards.map((c, i) => <Fragment key={i}>{c}</Fragment>)}
      {rb && !compact && (
        <>
          <div className="lin-arrow" aria-hidden="true"><ArrowRight /></div>
          <div className="lin-card laptop">
            <span className="who"><Laptop />Rebuilt on a laptop</span>
            <span className="val">{fmt(Math.round(rb.final * 10) / 10)}</span>
            <span className="when">{day(rb.date)} · best epoch {fmt(Math.round(rb.best * 10) / 10)}</span>
          </div>
        </>
      )}
    </div>
  );
}
