import { useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { getJSON, type PaperSummary } from '../api';

/**
 * arXiv's own address, on Provenome: swap "arxiv.org" for this site in any paper's link
 * (/abs/2306.15794, /abs/2306.15794v2, /pdf/2306.15794) and the paper opens, or starts being read.
 */
export function AbsPage() {
  const { id = '' } = useParams();
  const nav = useNavigate();
  useEffect(() => {
    const arxiv = id.replace(/v\d+$/, '').replace(/\.pdf$/, '');
    getJSON<{ papers: PaperSummary[] }>('/api/papers')
      .then((d) => nav(d.papers.some((p) => p.arxiv === arxiv) ? `/papers/${arxiv}` : `/add?arxiv=${arxiv}`, { replace: true }))
      .catch(() => nav(`/add?arxiv=${arxiv}`, { replace: true }));
  }, [id]);
  return <p className="muted">Opening arXiv {id}…</p>;
}
