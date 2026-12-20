import { Header, HeaderGlobalBar, HeaderName, SkipToContent, Theme } from '@carbon/react';
import { useEffect, useState } from 'react';
import { PageFooter, PartnerLogos, SpaceSwitcher } from './components/Shell';
import { MONITORING_PAGES, TEXTS, type Lang, type MonitoringPage, type Space } from './i18n';

// The console's interface is French only. The English texts and the toggle (components/Shell: LanguageToggle,
// i18n: loadLang / saveLang) stay in the code, not exposed. This is the interface only: the assistant still answers in
// the language of the question or of the user's stored preference.
const UI_LANG: Lang = 'fr';
import logoWhite from './assets/brand/mnt-rh-logo-white.png';
import markWhite from './assets/brand/mnt-rh-mark-white.png';
import ChatPage from './pages/Chat';
import MonitoringView from './pages/Monitoring';

interface Route {
  space: Space;
  page: 'chat' | MonitoringPage;
}

// #/chat, #/monitoring/<page>; the short #/<page> of the first version still works.
export function parseRoute(hash: string): Route {
  const parts = hash.replace(/^#\/?/, '').split('/').filter(Boolean);
  const name = (parts[0] === 'monitoring' ? (parts[1] ?? 'overview') : parts[0]) as MonitoringPage;
  if (MONITORING_PAGES.includes(name)) return { space: 'monitoring', page: name };
  return { space: 'chat', page: 'chat' };
}

const JURY_KEY = 'console-jury-mode';

function readJury(): boolean {
  try {
    return window.localStorage.getItem(JURY_KEY) === 'on';
  } catch {
    return false;
  }
}

export default function App() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));
  const lang = UI_LANG;
  // Jury mode: off by default, kept in this browser only.
  const [jury, setJury] = useState(() => readJury());
  const changeJury = (on: boolean) => {
    setJury(on);
    try {
      window.localStorage.setItem(JURY_KEY, on ? 'on' : 'off');
    } catch {
      // storage blocked: the choice lasts for this page only
    }
  };
  const t = TEXTS[lang];

  useEffect(() => {
    const onHash = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    document.title = `${t.pages[route.page]} · ${t.appName}`;
    document.documentElement.lang = lang;
  }, [route, lang, t]);

  // The chat space has a single page: no tab bar.
  const tabs = MONITORING_PAGES.map((p) => ({
    id: p,
    href: `#/monitoring/${p}`,
  }));

  return (
    <Theme theme="g10">
      <Header aria-label={t.appName} className="vc-header">
        <SkipToContent href="#main-content">{t.skip}</SkipToContent>
        <HeaderName href="#/chat" prefix="">
          <img className="vc-logo vc-logo--full" src={logoWhite} alt={t.appName} height={32} />
          <img className="vc-logo vc-logo--mark" src={markWhite} alt={t.appName} height={32} width={32} />
        </HeaderName>
        <PartnerLogos lang={lang} />
        <HeaderGlobalBar className="vc-header__actions">
          <SpaceSwitcher space={route.space} lang={lang} jury={jury} onJury={changeJury} />
        </HeaderGlobalBar>
      </Header>

      {route.space === 'monitoring' && (
        <nav className="vc-subnav" aria-label={t.spaceNav(t.spaces[route.space])}>
          <div className="vc-subnav__tabs">
            {tabs.map((tab) => (
              <a key={tab.id} href={tab.href} aria-current={tab.id === route.page ? 'page' : undefined}>
                {t.pages[tab.id]}
              </a>
            ))}
          </div>
        </nav>
      )}

      <main id="main-content" className={route.space === 'chat' ? 'console-main console-main--chat' : 'console-main'} tabIndex={-1}>
        {route.page === 'chat' ? <ChatPage lang={lang} jury={jury} /> : <MonitoringView key={route.page} page={route.page} lang={lang} />}
      </main>

      <PageFooter lang={lang} />
    </Theme>
  );
}
