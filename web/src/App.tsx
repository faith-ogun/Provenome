import { Route, Routes } from 'react-router-dom';
import { Shell } from './components/Shell';
import { LibraryPage } from './pages/Library';
import { AddPaperPage } from './pages/AddPaper';
import { OverviewPage } from './pages/Overview';
import { NumbersPage } from './pages/Numbers';
import { TimelinePage } from './pages/Timeline';
import { ChecksPage } from './pages/Checks';
import { RebuildsPage } from './pages/Rebuilds';
import { AskPage } from './pages/Ask';
import { ExplorePage } from './pages/Explore';
import { AcrossPage } from './pages/Across';
import { CensusPage } from './pages/Census';
import { AbsPage } from './pages/Abs';

export function App() {
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<LibraryPage />} />
        <Route path="/add" element={<AddPaperPage />} />
        <Route path="/across" element={<AcrossPage />} />
        <Route path="/census" element={<CensusPage />} />
        <Route path="/abs/:id" element={<AbsPage />} />
        <Route path="/pdf/:id" element={<AbsPage />} />
        <Route path="/across/explore" element={<ExplorePage store="library" />} />
        <Route path="/ledger" element={<ExplorePage store="ledger" />} />
        <Route path="/census/explore" element={<ExplorePage store="census" />} />
        <Route path="/papers/:arxiv" element={<OverviewPage />} />
        <Route path="/papers/:arxiv/numbers" element={<NumbersPage />} />
        <Route path="/papers/:arxiv/numbers/:slug" element={<NumbersPage />} />
        <Route path="/papers/:arxiv/timeline" element={<TimelinePage />} />
        <Route path="/papers/:arxiv/checks" element={<ChecksPage />} />
        <Route path="/papers/:arxiv/rebuilds" element={<RebuildsPage />} />
        <Route path="/papers/:arxiv/ask" element={<AskPage />} />
        <Route path="/papers/:arxiv/explore" element={<ExplorePage />} />
        <Route path="*" element={<LibraryPage />} />
      </Routes>
    </Shell>
  );
}
