import {
  Content,
  Header,
  HeaderName,
  SideNav,
  SideNavItems,
  SideNavLink,
  SkipToContent,
  Theme,
} from '@carbon/react';
import { useEffect, useState } from 'react';
import ChatPage from './pages/Chat';
import MonitoringPage from './pages/Monitoring';

export const PAGES = [
  { id: 'chat', title: 'Chat demo' },
  { id: 'overview', title: 'Overview' },
  { id: 'pipeline', title: 'Pipeline' },
  { id: 'routes', title: 'Routes & understanding' },
  { id: 'security', title: 'Security' },
  { id: 'rag', title: 'RAG' },
  { id: 'learning', title: 'Learning' },
] as const;

type PageId = (typeof PAGES)[number]['id'];

function current(): PageId {
  const id = window.location.hash.replace(/^#\/?/, '');
  return (PAGES.find((p) => p.id === id)?.id ?? 'chat') as PageId;
}

export default function App() {
  const [page, setPage] = useState<PageId>(current());

  useEffect(() => {
    const onHash = () => setPage(current());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    const title = PAGES.find((p) => p.id === page)?.title ?? '';
    document.title = `${title} · MNT-RH Assistant console`;
  }, [page]);

  return (
    <Theme theme="g10">
      <Header aria-label="MNT-RH Assistant console">
        <SkipToContent />
        <HeaderName href="#/chat" prefix="MNT-RH Assistant">
          Console
        </HeaderName>
      </Header>
      <SideNav aria-label="Pages" expanded isPersistent isChildOfHeader={false}>
        <SideNavItems>
          {PAGES.map((p) => (
            <SideNavLink key={p.id} href={`#/${p.id}`} isActive={p.id === page} aria-current={p.id === page ? 'page' : undefined}>
              {p.title}
            </SideNavLink>
          ))}
        </SideNavItems>
      </SideNav>
      <Content id="main-content" className="console-main">
        {page === 'chat' ? <ChatPage /> : <MonitoringPage key={page} page={page} title={PAGES.find((p) => p.id === page)!.title} />}
      </Content>
    </Theme>
  );
}
