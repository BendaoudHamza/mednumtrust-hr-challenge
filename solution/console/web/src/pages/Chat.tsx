import {
  Button,
  Dropdown,
  IconButton,
  InlineLoading,
  InlineNotification,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Tag,
  TextArea,
} from '@carbon/react';
import { ChevronDown, ChevronUp, Document, Renew, SendFilled, ThumbsDown, ThumbsUp } from '@carbon/icons-react';
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { getPersonas, newSessionId, sendChat, sendFeedback, type ChatAnswer, type Persona } from '../api';
import markBlue from '../assets/brand/mnt-rh-mark-blue.png';
import { documentTitle, explanation } from '../explain';
import { TEXTS, type Lang, type Texts } from '../i18n';

interface Turn {
  id: number;
  question: string;
  answer?: ChatAnswer;
  failure?: string;
}

const LIMIT = 2000;
const NEAR_LIMIT = 1800;
const FALLBACK: Persona[] = [
  { id: 'employee', label: 'Employee 43', role: 'employee', employee_id: 43 },
  { id: 'manager', label: 'Manager 29', role: 'manager', employee_id: 29 },
  { id: 'hr_admin', label: 'HR admin 11', role: 'hr_admin', employee_id: 11 },
];
// The fixed sentences the assistant uses when it has nothing to give (documents and database).
const NOT_FOUND = /^(je ne trouve pas|i cannot find|aucun résultat|there is no result)/i;

export function answerStatus(a: ChatAnswer): 'refused' | 'clarify' | 'notFound' | null {
  if (a.refused) return 'refused';
  if (a.needs_clarification) return 'clarify';
  if ((a.sql_result && a.sql_result.rows.length === 0) || NOT_FOUND.test(a.answer.trim())) return 'notFound';
  return null;
}

export function documentName(sourceId: string): string {
  return sourceId.split('/').pop() ?? sourceId;
}

// The cited documents, once each: a readable title on the chip, the file name on hover.
function citedDocuments(a: ChatAnswer): { title: string; file: string }[] {
  const files = [...new Set(a.sources.map((s) => documentName(s.source_id)))];
  return files.map((file) => ({ title: documentTitle(file), file }));
}

// Every text below comes from the API or from the user: React escapes it. Nothing is rendered as HTML.
export default function ChatPage({ lang, jury }: { lang: Lang; jury: boolean }) {
  const t = TEXTS[lang];
  const [personas, setPersonas] = useState<Persona[]>(FALLBACK);
  const [persona, setPersona] = useState('employee');
  const [sessionId, setSessionId] = useState(newSessionId);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const counter = useRef(0);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    getPersonas()
      .then((list) => {
        if (list.length) setPersonas(list);
      })
      .catch((exc: Error) => setFailure(exc.message));
  }, []);

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' });
  }, [turns]);

  // The composer grows with its text, up to about eight lines.
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [message]);

  const reset = (next = persona) => {
    setPersona(next);
    setSessionId(newSessionId());
    setTurns([]);
    box.current?.focus();
  };

  const ask = async (text = message) => {
    const question = text.trim();
    if (!question || busy) return;
    const id = ++counter.current;
    setTurns((x) => [...x, { id, question }]);
    setMessage('');
    setBusy(true);
    try {
      const answer = await sendChat(persona, sessionId, question);
      setTurns((x) => x.map((y) => (y.id === id ? { ...y, answer } : y)));
    } catch (exc) {
      setTurns((x) => x.map((y) => (y.id === id ? { ...y, failure: (exc as Error).message } : y)));
    } finally {
      setBusy(false);
      box.current?.focus();
    }
  };

  const current = personas.find((p) => p.id === persona) ?? personas[0];
  const suggestions = t.suggestions[persona] ?? t.suggestions.employee;
  return (
    <section aria-labelledby="page-title" className="chat">
      <h1 id="page-title" className="visually-hidden">
        {t.pages.chat}
      </h1>
      <div className="chat-top">
        <div className="chat-persona">
          <Dropdown
            id="persona"
            titleText={t.persona}
            label={t.persona}
            size="md"
            items={personas}
            selectedItem={current}
            itemToString={(p: Persona | null) => (p ? `${t.personaName[p.id] ?? p.label} · ${t.roleTag(p.id, p.employee_id)}` : '')}
            itemToElement={(p: Persona) => <PersonaItem persona={p} t={t} />}
            renderSelectedItem={(p: Persona) => <PersonaItem persona={p} t={t} />}
            onChange={({ selectedItem }: { selectedItem: Persona | null }) => {
              if (selectedItem) reset(selectedItem.id);
            }}
            disabled={busy}
          />
        </div>
        <Button kind="ghost" size="md" renderIcon={Renew} onClick={() => reset()} disabled={busy}>
          {t.newSession}
        </Button>
      </div>
      {failure && <InlineNotification kind="error" title={t.appName} subtitle={t.personasFailed(failure)} lowContrast hideCloseButton />}

      <div className="chat-messages" aria-live="polite" aria-busy={busy}>
        {turns.length === 0 && (
          <div className="welcome">
            <div className="assistant-row">
              <Avatar />
              <div className="assistant-card">
                <p>{t.welcome}</p>
              </div>
            </div>
            <ul className="suggestions" aria-label={t.suggestionsLabel}>
              {suggestions.map((s) => (
                <li key={s.text}>
                  <button
                    type="button"
                    className={s.security ? 'suggestion security' : 'suggestion'}
                    onClick={() => void ask(s.text)}
                    disabled={busy}
                  >
                    {s.security && <span className="suggestion-kind">{t.securityDemo}</span>}
                    {s.text}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {turns.map((turn) => (
          <TurnView key={turn.id} turn={turn} persona={current} sessionId={sessionId} jury={jury} lang={lang} t={t} />
        ))}
        <div ref={end} />
      </div>

      <form
        className="chat-composer"
        onSubmit={(e) => {
          e.preventDefault();
          void ask();
        }}
      >
        <label htmlFor="message" className="visually-hidden">
          {t.yourQuestion}
        </label>
        <div className="composer-box">
          <textarea
            id="message"
            ref={box}
            rows={1}
            maxLength={LIMIT}
            placeholder={t.placeholder}
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void ask();
              }
            }}
          />
          <IconButton type="submit" kind="primary" size="md" label={t.send} className="send-button" disabled={busy || !message.trim()}>
            <SendFilled />
          </IconButton>
        </div>
        <div className="composer-help">
          <span>{t.composerHint}</span>
          {message.length >= NEAR_LIMIT && (
            <span className="composer-count" aria-live="polite">
              {message.length} / {LIMIT}
            </span>
          )}
        </div>
      </form>
    </section>
  );
}

function initials(id: string): string {
  return ({ employee: 'EM', manager: 'MG', hr_admin: 'RH' } as Record<string, string>)[id] ?? id.slice(0, 2).toUpperCase();
}

function PersonaItem({ persona, t }: { persona: Persona; t: Texts }) {
  return (
    <span className="persona-item">
      <span className={`persona-avatar ${persona.id}`} aria-hidden="true">
        {initials(persona.id)}
      </span>
      <span className="persona-name">{t.personaName[persona.id] ?? persona.label}</span>
      <Tag size="sm" type="cool-gray">
        {t.roleTag(persona.id, persona.employee_id)}
      </Tag>
    </span>
  );
}

function Avatar() {
  return <img className="assistant-avatar" src={markBlue} alt="MNT-RH Assistant" width={32} height={32} />;
}

function TurnView({
  turn,
  persona,
  sessionId,
  jury,
  lang,
  t,
}: {
  turn: Turn;
  persona: Persona;
  sessionId: string;
  jury: boolean;
  lang: Lang;
  t: Texts;
}) {
  const a = turn.answer;
  const kind = a ? answerStatus(a) : null;
  const docs = a ? citedDocuments(a) : [];
  return (
    <>
      <div className="user-row">
        <div className="user-bubble">
          <span className="visually-hidden">{t.you} : </span>
          {turn.question}
        </div>
      </div>
      <div className="assistant-row">
        <Avatar />
        <div className="assistant-card">
          {!a && !turn.failure && <InlineLoading description={t.thinking} />}
          {turn.failure && (
            <InlineNotification kind="error" title={t.noAnswer} subtitle={t.unreachable(turn.failure)} lowContrast hideCloseButton />
          )}
          {a && (
            <>
              {kind && (
                <div className="answer-status">
                  {kind === 'refused' && (
                    <Tag type="red" size="sm">
                      {t.statusRefused}
                    </Tag>
                  )}
                  {kind === 'clarify' && (
                    <Tag type="blue" size="sm">
                      {t.statusClarify}
                    </Tag>
                  )}
                  {kind === 'notFound' && (
                    <Tag type="gray" size="sm">
                      {t.statusNotFound}
                    </Tag>
                  )}
                </div>
              )}
              <div className="answer-text">{a.answer}</div>
              {docs.length > 0 && (
                <ul className="citations" aria-label={t.sources}>
                  {docs.map((d) => (
                    <li key={d.file} className="citation" title={d.file}>
                      <Document size={12} aria-hidden="true" />
                      <span>{d.title}</span>
                    </li>
                  ))}
                </ul>
              )}
              <div className="answer-tools">
                <Details answer={a} question={turn.question} persona={persona} jury={jury} lang={lang} t={t} />
                <Feedback answer={a} persona={persona.id} sessionId={sessionId} t={t} />
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}

/**
 * "How I found this answer": one closed link. A normal user reads one plain sentence (the HR data consulted, or the
 * documents cited); no SQL, table or route. Refusals, clarifications and "not found" answers get no link. With the
 * jury mode on, a second part shows the route, the rewritten question, the SQL and its result table.
 */
export function Details({
  answer,
  question,
  persona,
  jury,
  lang,
  t,
}: {
  answer: ChatAnswer;
  question: string;
  persona: Persona;
  jury: boolean;
  lang: Lang;
  t: Texts;
}) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const result = answer.sql_result;
  const rewritten = answer.rewritten_question?.trim();
  const plain = explanation(answer, persona.role, persona.employee_id ?? null, lang, answerStatus(answer) !== null);
  const technical: { key: string; title: string; body: ReactNode }[] = [];
  if (jury && answer.route) technical.push({ key: 'route', title: t.route, body: <code className="details-code">{answer.route}</code> });
  if (jury && rewritten && rewritten !== question.trim())
    technical.push({ key: 'rewritten', title: t.rewritten, body: <p>{rewritten}</p> });
  if (jury && answer.sql)
    technical.push({
      key: 'sql',
      title: result ? `${t.sql} · ${t.result(result.rows.length)}` : t.sql,
      body: (
        <>
          <pre className="sql">{answer.sql}</pre>
          {result && result.rows.length === 0 && <p className="empty-note">{t.emptyResult}</p>}
          {result && result.rows.length > 0 && (
            <div className="result-table">
              <Table size="sm" aria-label={t.resultLabel}>
                <TableHead>
                  <TableRow>
                    {result.columns.map((c) => (
                      <TableHeader key={c}>{c}</TableHeader>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {result.rows.map((row, i) => (
                    <TableRow key={i}>
                      {row.map((v, j) => (
                        <TableCell key={j}>{v === null || v === undefined ? '–' : String(v)}</TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </>
      ),
    });
  if (plain.length === 0 && technical.length === 0) return null;
  return (
    <div className="details">
      <button type="button" className="details-link" aria-expanded={open} aria-controls={panel} onClick={() => setOpen((o) => !o)}>
        {t.howFound}
        {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
      </button>
      <div id={panel} hidden={!open} className="details-panel">
        {open && (
          <>
            {plain.map((line) => (
              <p key={line} className="details-plain">
                {line}
              </p>
            ))}
            {technical.length > 0 && (
              <section className="details-jury" aria-label={t.juryDetails}>
                <h3 className="details-jury__title">{t.juryDetails}</h3>
                <dl>
                  {technical.map((item) => (
                    <div key={item.key} className="details-item">
                      <dt>{item.title}</dt>
                      <dd>{item.body}</dd>
                    </div>
                  ))}
                </dl>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function Feedback({ answer, persona, sessionId, t }: { answer: ChatAnswer; persona: string; sessionId: string; t: Texts }) {
  const [rating, setRating] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const [correction, setCorrection] = useState('');
  const [status, setStatus] = useState<{
    kind: 'success' | 'error';
    text: string;
  } | null>(null);
  const [busy, setBusy] = useState(false);

  const send = async (value: number | null, text: string | null) => {
    setBusy(true);
    try {
      const out = await sendFeedback(persona, sessionId, answer.message_id, value, text);
      setStatus(out.ok ? { kind: 'success', text: text ? t.correctionSent : t.ratingSaved } : { kind: 'error', text: t.notRecorded });
      if (text) {
        setOpen(false);
        setCorrection('');
      }
    } catch (exc) {
      setStatus({
        kind: 'error',
        text: `${t.notRecorded} (${(exc as Error).message})`,
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={rating !== null || open || status ? 'feedback used' : 'feedback'}>
      <div className="feedback-buttons">
        <IconButton
          label={t.good}
          kind="ghost"
          size="sm"
          className={rating === 1 ? 'chosen' : undefined}
          aria-pressed={rating === 1}
          disabled={busy}
          onClick={() => {
            setRating(1);
            void send(1, null);
          }}
        >
          <ThumbsUp />
        </IconButton>
        <IconButton
          label={t.bad}
          kind="ghost"
          size="sm"
          className={rating === -1 ? 'chosen' : undefined}
          aria-pressed={rating === -1}
          disabled={busy}
          onClick={() => {
            setRating(-1);
            setOpen(true);
            void send(-1, null);
          }}
        >
          <ThumbsDown />
        </IconButton>
        <Button kind="ghost" size="sm" onClick={() => setOpen((o) => !o)} disabled={busy}>
          {open ? t.hideCorrection : t.suggest}
        </Button>
      </div>
      {open && (
        <form
          className="correction-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (correction.trim()) void send(rating ?? -1, correction.trim());
          }}
        >
          <TextArea
            id={`correction-${answer.message_id}`}
            labelText={t.correctionLabel}
            helperText={t.correctionHelp}
            rows={2}
            maxCount={LIMIT}
            enableCounter
            value={correction}
            onChange={(e) => setCorrection(e.target.value)}
          />
          <Button type="submit" size="sm" kind="secondary" disabled={busy || !correction.trim()}>
            {t.sendCorrection}
          </Button>
        </form>
      )}
      {status && (
        <div role="status" className="feedback-status">
          <InlineNotification
            kind={status.kind}
            title={status.kind === 'success' ? t.feedback : t.feedbackFailed}
            subtitle={status.text}
            lowContrast
            hideCloseButton
          />
        </div>
      )}
    </div>
  );
}
