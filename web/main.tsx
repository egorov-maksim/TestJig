import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';

import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Theme} from '@astryxdesign/core/theme';
import {TopNav, TopNavHeading, TopNavItem} from '@astryxdesign/core/TopNav';

import {themes, defaultThemeSlug} from '../astryx-themes.js';
import LatestTestsPage from './pages/latest-tests';
import RepeatWingsPage from './pages/repeat-wings';
import SettingsPage from './pages/settings';
import TestDetailPage from './pages/test-detail';

// Pages, chosen by path; links between them are ordinary page loads.
//   /             latest tests
//   /test/<id>    one test
//   /wings        repeat wings (?min=&page=)
//   /settings     warning rules and config.json
const path = window.location.pathname;
const isWings = /^\/wings\/?$/.test(path);
const isSettings = /^\/settings\/?$/.test(path);

function Page() {
  const match = path.match(/^\/test\/(\d+)\/?$/);
  if (match) {
    return <TestDetailPage testId={Number(match[1])} />;
  }
  if (isSettings) {
    return <SettingsPage />;
  }
  return isWings ? <RepeatWingsPage /> : <LatestTestsPage />;
}

const nav = (
  <TopNav
    label="SmartWing"
    heading={<TopNavHeading heading="SmartWing Tests" headingHref="/" />}
    startContent={
      <>
        <TopNavItem label="Latest tests" href="/" isSelected={path === '/'} />
        <TopNavItem label="Repeat wings" href="/wings" isSelected={isWings} />
        <TopNavItem label="Settings" href="/settings" isSelected={isSettings} />
      </>
    }
  />
);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Theme theme={themes[defaultThemeSlug]}>
      <AppShell topNav={nav}>
        <Page />
      </AppShell>
    </Theme>
  </StrictMode>,
);
