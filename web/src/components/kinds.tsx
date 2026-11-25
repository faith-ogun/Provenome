import type { LucideIcon } from 'lucide-react';
import {
  Quote, Package, Database, Target, SlidersHorizontal, GitCommitHorizontal, CircleHelp, Laptop,
  FileText, MessageSquareWarning, EyeOff, NotebookPen, ShieldAlert,
} from 'lucide-react';

/* One colour and one icon per kind of evidence, used everywhere it appears. */
export type Kind = 'claim' | 'checkpoint' | 'data' | 'scoring' | 'settings' | 'code' | 'why' | 'rebuild' | 'paper' | 'issue' | 'draft' | 'note' | 'check';

const MAP: Record<Kind, { icon: LucideIcon; color: string; name: string }> = {
  claim: { icon: Quote, color: 'claim', name: 'Claim' },
  checkpoint: { icon: Package, color: 'checkpoint', name: 'Checkpoint' },
  data: { icon: Database, color: 'data', name: 'Data' },
  scoring: { icon: Target, color: 'scoring', name: 'Scoring' },
  settings: { icon: SlidersHorizontal, color: 'settings', name: 'Settings' },
  code: { icon: GitCommitHorizontal, color: 'code', name: 'Code change' },
  why: { icon: CircleHelp, color: 'why', name: 'Reason' },
  rebuild: { icon: Laptop, color: 'rebuild', name: 'Rebuild' },
  paper: { icon: FileText, color: 'paper', name: 'Paper version' },
  issue: { icon: MessageSquareWarning, color: 'issue', name: 'Issue' },
  draft: { icon: EyeOff, color: 'scoring', name: 'Hidden draft' },
  note: { icon: NotebookPen, color: 'data', name: 'Reviewer note' },
  check: { icon: ShieldAlert, color: 'why', name: 'Check' },
};

export const kindInfo = (k: Kind) => MAP[k];

export function KindTile({ kind, size }: { kind: Kind; size?: 'sm' | 'lg' }) {
  const { icon: Icon, color } = MAP[kind];
  return (
    <span className={`tile ${size ?? ''}`} style={{ background: `var(--k-${color}-soft)`, color: `var(--k-${color})` }} aria-hidden="true">
      <Icon strokeWidth={2} />
    </span>
  );
}

export function Tile({ icon: Icon, color, size }: { icon: LucideIcon; color: string; size?: 'sm' | 'lg' }) {
  return (
    <span className={`tile ${size ?? ''}`} style={{ background: `var(--${color}-soft)`, color: `var(--${color})` }} aria-hidden="true">
      <Icon strokeWidth={2} />
    </span>
  );
}

export function Severity({ s }: { s: string }) {
  const label = s === 'fail' ? 'Fails' : s === 'warn' ? 'Worth a look' : 'Note';
  return <span className={`chip ${s === 'fail' ? 'fail' : s === 'warn' ? 'moved' : 'neutral'}`}>{label}</span>;
}
