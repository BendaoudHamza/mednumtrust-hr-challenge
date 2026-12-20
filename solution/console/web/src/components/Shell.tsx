// The console shell, as in the team's phase-1 web app: AXA-blue Carbon header with the product wordmark, the event
// partners and a space switcher (Chat / Monitoring) that also holds the jury-mode toggle; one grey footer line.
import { HeaderPanel, Tag, Toggle } from '@carbon/react';
import { Checkmark, ChevronDown, UserAvatar } from '@carbon/icons-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { TEXTS, type Lang, type Space } from '../i18n';
import axaLogo from '../assets/partners/axa-white.png';
import centraleLogo from '../assets/partners/centrale-casablanca-white.png';
import secdojoLogo from '../assets/partners/secdojo-white.png';

const SPACES: Space[] = ['chat', 'monitoring'];
const PANEL_ID = 'console-space-panel';
export const SPACE_HOME: Record<Space, string> = { chat: '#/chat', monitoring: '#/monitoring/overview' };

/** Top-right space switcher. It only changes the view: the demo has no sign-in. */
export function SpaceSwitcher({ space, lang, jury, onJury }: { space: Space; lang: Lang; jury: boolean; onJury: (on: boolean) => void }) {
  const t = TEXTS[lang];
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  const close = useCallback(() => {
    setOpen(false);
    button.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return undefined;
    panel.current?.querySelector<HTMLElement>('a[aria-current="page"], a')?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close();
    };
    const onPointer = (e: MouseEvent) => {
      const target = e.target as Node;
      if (!panel.current?.contains(target) && !button.current?.contains(target)) setOpen(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('mousedown', onPointer);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('mousedown', onPointer);
    };
  }, [open, close]);

  return (
    <>
      <button
        ref={button}
        type="button"
        className="vc-space-button"
        aria-expanded={open}
        aria-controls={PANEL_ID}
        aria-label={t.openSpaces(t.spaces[space])}
        onClick={() => setOpen((o) => !o)}
      >
        <UserAvatar size={24} aria-hidden="true" />
        <span className="vc-space-button__text">{t.spaces[space]}</span>
        <ChevronDown size={20} aria-hidden="true" className="vc-space-button__chevron" />
      </button>
      <HeaderPanel {...({ id: PANEL_ID } as object)} ref={panel} expanded={open} addFocusListeners={false} className="vc-space-panel">
        {open && (
          <div
            role="region"
            aria-labelledby="console-space-panel-title"
            onBlur={(e) => {
              const next = e.relatedTarget as Node | null;
              if (next && !panel.current?.contains(next) && next !== button.current) setOpen(false);
            }}
          >
            <div className="vc-space-panel__head">
              <h2 id="console-space-panel-title" className="vc-space-panel__title">
                {t.switchSpace}
              </h2>
              <Tag type="cool-gray" size="sm">
                {t.noSignIn}
              </Tag>
            </div>
            <ul className="vc-space-panel__list">
              {SPACES.map((s) => (
                <li key={s}>
                  <a href={SPACE_HOME[s]} aria-current={s === space ? 'page' : undefined} onClick={() => setOpen(false)}>
                    <span className="vc-space-panel__name">
                      {t.spaces[s]}
                      {s === space && <Checkmark size={16} aria-hidden="true" />}
                    </span>
                    <span className="vc-space-panel__description">{t.spaceDescriptions[s]}</span>
                  </a>
                </li>
              ))}
            </ul>
            <div className="vc-space-panel__jury">
              <Toggle
                id="console-jury-mode"
                size="sm"
                labelText={t.juryMode}
                labelA="Off"
                labelB="On"
                hideLabel={false}
                toggled={jury}
                onToggle={(on: boolean) => onJury(on)}
              />
              <p className="vc-space-panel__description">{t.juryModeHelp}</p>
            </div>
          </div>
        )}
      </HeaderPanel>
    </>
  );
}

/** FR / EN toggle in the header. */
export function LanguageToggle({ lang, onChange }: { lang: Lang; onChange: (lang: Lang) => void }) {
  const options: { id: Lang; text: string; name: string }[] = [
    { id: 'fr', text: 'FR', name: 'Français' },
    { id: 'en', text: 'EN', name: 'English' },
  ];
  return (
    <div className="vc-lang" role="group" aria-label="Langue / Language">
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          lang={o.id}
          className="vc-lang__button"
          aria-pressed={lang === o.id}
          aria-label={o.name}
          onClick={() => onChange(o.id)}
        >
          {o.text}
        </button>
      ))}
    </div>
  );
}

/** Event partners, inside the blue header (white logos, never on white). Each logo has its own height so the marks look equal. */
export function PartnerLogos({ lang }: { lang: Lang }) {
  const t = TEXTS[lang];
  const logos = [
    { src: axaLogo, alt: 'AXA', className: 'vc-partner--axa' },
    { src: centraleLogo, alt: 'Centrale Casablanca', className: 'vc-partner--centrale' },
    { src: secdojoLogo, alt: 'SecDojo', className: 'vc-partner--secdojo' },
  ];
  return (
    <div className="vc-partners">
      <span className="vc-partners__divider" aria-hidden="true" />
      <ul className="vc-partners__logos" aria-label={t.partners}>
        {logos.map((l, i) => (
          <li key={l.alt}>
            {i > 0 && (
              <span className="vc-partners__times" aria-hidden="true">
                ×
              </span>
            )}
            <img src={l.src} alt={l.alt} className={`vc-partner ${l.className}`} />
          </li>
        ))}
      </ul>
      <span className="vc-partners__caption">{t.event}</span>
    </div>
  );
}

/** One small grey line at the bottom of every page. */
export function PageFooter({ lang }: { lang: Lang }) {
  return (
    <footer className="vc-footer" lang={lang}>
      {TEXTS[lang].footer}
    </footer>
  );
}
