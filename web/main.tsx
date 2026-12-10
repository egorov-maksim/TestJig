import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';

import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Theme} from '@astryxdesign/core/theme';

import {themes, defaultThemeSlug} from '../astryx-themes.js';
import LatestTestsPage from './pages/latest-tests';
import TestDetailPage from './pages/test-detail';

// Two pages, chosen by path; links between them are ordinary page loads.
//   /             latest tests
//   /test/<id>    one test
function Page() {
  const match = window.location.pathname.match(/^\/test\/(\d+)\/?$/);
  return match ? <TestDetailPage testId={Number(match[1])} /> : <LatestTestsPage />;
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Theme theme={themes[defaultThemeSlug]}>
      <AppShell>
        <Page />
      </AppShell>
    </Theme>
  </StrictMode>,
);
