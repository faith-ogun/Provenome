import { useEffect, type ReactNode } from 'react';
import { Link, NavLink, useLocation, useMatch } from 'react-router-dom';
import { LayoutDashboard, Table2, History, ShieldAlert, Laptop, ChevronRight, CalendarClock, Library, Plus, FileText, Sparkles, Network, GitCompareArrows, ScanSearch, Waypoints } from 'lucide-react';
import { useApi, day, shortName, type Overview, type PaperSummary } from '../api';
import { useAsOf } from '../state';

export function Shell({ children }: { children: ReactNode }) {
  const m = useMatch('/papers/:arxiv/*');
  const arxiv = m?.params.arxiv ?? null;
  const { pathname } = useLocation();
  // Read the library again on the home page and whenever a different paper opens, so a paper just added appears.
  const lib = useApi<{ papers: PaperSummary[] }>(`/api/papers?at=${pathname === '/' ? 'home' : arxiv ?? 'other'}`);
  const ov = useApi<Overview>(arxiv ? `/api/papers/${arxiv}` : null);
  const { at, setAt, versions, setVersions } = useAsOf();

  useEffect(() => {
    if (ov.data && arxiv && ov.data.paper.arxiv === arxiv) setVersions(ov.data.versions.map((v) => v.name));
  }, [ov.data, arxiv]);

  const base = `/papers/${arxiv}`;
  const c = ov.data?.counts;
  const pages = [
    { to: base, label: 'Overview', icon: LayoutDashboard, end: true },
    { to: `${base}/numbers`, label: 'Numbers', icon: Table2, count: c?.numbers },
    { to: `${base}/timeline`, label: 'Timeline', icon: History },
    { to: `${base}/checks`, label: 'Checks', icon: ShieldAlert, count: c ? (c.checks.fail ?? 0) + (c.checks.warn ?? 0) : undefined },
    { to: `${base}/rebuilds`, label: 'Rebuilds', icon: Laptop, count: c?.rebuilds },
    { to: `${base}/ask`, label: 'Ask', icon: Sparkles },
    { to: `${base}/explore`, label: 'Explore', icon: Network },
  ];
  const here = pages.find((p) => (p.end ? pathname === p.to : pathname.startsWith(p.to)))?.label;
  const paper = ov.data?.paper;

  return (
    <div className="app">
      <aside className="sidebar">
        <Link to="/" className="brand" aria-label="Provenome library">
          <img src="/brand/mark.png" alt="" />
          <div><b>Provenome</b><span>trace every result</span></div>
        </Link>

        <Link to="/add" className="btn primary add-btn"><Plus />Add a paper</Link>

        {arxiv && (
          <nav className="nav-group pages" aria-label="This paper">
            <div className="nav-label">This paper</div>
            {pages.map(({ to, label, icon: Icon, end, count }) => (
              <NavLink key={to} to={to} end={end} className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
                <Icon size={20} strokeWidth={2} />{label}
                {count != null && count > 0 && <span className="count">{count}</span>}
              </NavLink>
            ))}
          </nav>
        )}
        <nav className="nav-group" aria-label="Library">
          <div className="nav-label">Library</div>
          <NavLink to="/" end className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
            <Library size={20} />All papers<span className="count">{lib.data?.papers.length ?? ''}</span>
          </NavLink>
          <NavLink to="/across" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
            <GitCompareArrows size={20} />Across papers
          </NavLink>
          <NavLink to="/census" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
            <ScanSearch size={20} />Census
          </NavLink>
          <NavLink to="/ledger" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
            <Waypoints size={20} />Ledger
          </NavLink>
        </nav>
        <nav className="nav-group papers" aria-label="Papers in the library">
          {lib.data?.papers.map((p) => (
            <NavLink key={p.arxiv} to={`/papers/${p.arxiv}`} className={() => `nav-link paper${arxiv === p.arxiv ? ' current' : ''}`}>
              <FileText size={18} />
              <span className="paper-name">{shortName(p)}</span>
              {p.changed > 0 && <span className="count warn">{p.changed}</span>}
            </NavLink>
          ))}
        </nav>

      </aside>

      <div className="main">
        <header className="topbar">
          <div className="crumbs">
            <Link to="/">Library</Link>
            {paper && <><ChevronRight size={16} /><Link to={base}>{shortName(paper)}</Link></>}
            {here && here !== 'Overview' && <><ChevronRight size={16} /><b>{here}</b></>}
            {pathname.startsWith('/across') && <><ChevronRight size={16} /><Link to="/across">Across papers</Link></>}
            {pathname === '/across/explore' && <><ChevronRight size={16} /><b>Explore</b></>}
            {pathname === '/census' && <><ChevronRight size={16} /><b>Census</b></>}
            {pathname === '/census/explore' && <><ChevronRight size={16} /><Link to="/census">Census</Link><ChevronRight size={16} /><b>Explore</b></>}
            {pathname === '/ledger' && <><ChevronRight size={16} /><b>Ledger</b></>}
          </div>
          {arxiv && versions.length > 1 && (
            <div className="asof">
              <CalendarClock size={18} />
              <span className="asof-label">Show the paper as of</span>
              <div className="seg" role="group" aria-label="Paper version">
                {versions.map((v) => {
                  const ver = ov.data?.versions.find((x) => x.name === v);
                  return (
                    <button key={v} type="button" aria-pressed={at === v} onClick={() => setAt(v)}>
                      {v} <span className="sub">{day(ver?.date)}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
