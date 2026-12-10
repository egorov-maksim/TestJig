import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';

import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Theme} from '@astryxdesign/core/theme';

import {themes, defaultThemeSlug} from '../astryx-themes.js';
import TablePage from './pages/table-page';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Theme theme={themes[defaultThemeSlug]}>
      <AppShell>
        <TablePage />
      </AppShell>
    </Theme>
  </StrictMode>,
);
