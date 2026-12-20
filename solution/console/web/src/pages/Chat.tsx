import {
  Button,
  IconButton,
  InlineLoading,
  InlineNotification,
  Select,
  SelectItem,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Tag,
  TextArea,
} from '@carbon/react';
import { Add, ChevronDown, ChevronUp, Send, ThumbsDown, ThumbsUp } from '@carbon/icons-react';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { getPersonas, newSessionId, sendChat, sendFeedback, type ChatAnswer, type Persona } from '../api';
import { TEXTS, type Lang, type Texts } from '../i18n';

interface Turn {
  id: number;
  question: string;
  answer?: ChatAnswer;
  failure?: string;
}

// Every text below comes from the API or from the user: React escapes it. Nothing is rendered as HTML.
export default function ChatPage({ lang }: { lang: Lang }) {
  const t = TEXTS[lang];
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [persona, setPersona] = useState('employee');
  const [sessionId, setSessionId] = useState(newSessionId);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const counter = useRef(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    heading.current?.focus();
    getPersonas()
      .then(setPersonas)
      .catch((exc: Error) => setFailure(exc.message));
  }, []);

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' });
  }, [turns]);

  const reset = (next = persona) => {
    setPersona(next);
    setSessionId(newSessionId());
    setTurns([]);
  };

  const ask = async () => {
    const question = message.trim();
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
    }
  };

  const current = personas.find((p) => p.id === persona);
  return (
    <section aria-labelledby="page-title" className="chat">
      <div>
        <div className="page-head">
          <div>
            <h1 id="page-title" ref={heading} tabIndex={-1}>
              {t.pages.chat}
            </h1>
            <p>{t.chatIntro}</p>
          </div>
          <div className="controls">
            <Select id="persona" labelText={t.persona} value={persona} onChange={(e) => reset(e.target.value)} disabled={busy}>
              {(personas.length ? personas : [{ id: 'employee', label: 'Employee 43' } as Persona]).map((p) => (
                <SelectItem key={p.id} value={p.id} text={p.label} />
              ))}
            </Select>
            <Button kind="tertiary" size="md" renderIcon={Add} onClick={() => reset()} disabled={busy}>
              {t.newSession}
            </Button>
          </div>
        </div>
        {failure && <InlineNotification kind="error" title={t.appName} subtitle={t.personasFailed(failure)} lowContrast hideCloseButton />}
        <div className="tags">
          <Tag type="blue" title={current ? t.signedInAs(current.label) : undefined}>
            {current ? `${current.label} · ${current.role}` : t.demoPersona}
          </Tag>
          <Tag type="gray">
            {t.session} {sessionId.slice(-6)}
          </Tag>
        </div>
        <div className="messages" aria-live="polite">
          {turns.length === 0 && <p className="empty-note">{t.noMessage}</p>}
          {turns.map((turn) => (
            <TurnView key={turn.id} turn={turn} persona={persona} sessionId={sessionId} t={t} />
          ))}
          <div ref={end} />
        </div>
      </div>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          void ask();
        }}
      >
        <TextArea
          id="message"
          labelText={t.yourQuestion}
          rows={2}
          maxCount={2000}
          enableCounter
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              void ask();
            }
          }}
        />
        <Button type="submit" renderIcon={Send} disabled={busy || !message.trim()}>
          {busy ? t.waiting : t.send}
        </Button>
      </form>
    </section>
  );
}

function documentName(sourceId: string): string {
  return sourceId.split('/').pop() ?? sourceId;
}

function TurnView({ turn, persona, sessionId, t }: { turn: Turn; persona: string; sessionId: string; t: Texts }) {
  const a = turn.answer;
  return (
    <>
      <div className="bubble user">
        <div className="who">{t.you}</div>
        {turn.question}
      </div>
      <div className="bubble">
        <div className="who">{t.assistant}</div>
        {!a && !turn.failure && <InlineLoading description={t.answering} />}
        {turn.failure && <InlineNotification kind="error" title={t.noAnswer} subtitle={t.unreachable(turn.failure)} lowContrast hideCloseButton />}
        {a && (
          <>
            {a.answer}
            {(a.refused || a.needs_clarification) && (
              <div className="flags">
                {a.refused && <Tag type="red">{t.refused}</Tag>}
                {a.needs_clarification && <Tag type="purple">{t.clarification}</Tag>}
              </div>
            )}
            <Feedback answer={a} persona={persona} sessionId={sessionId} t={t} />
            <Details answer={a} question={turn.question} t={t} />
          </>
        )}
      </div>
    </>
  );
}

/** One discreet link, closed by default; only the items this answer has. */
export function Details({ answer, question, t }: { answer: ChatAnswer; question: string; t: Texts }) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const result = answer.sql_result;
  const rewritten = answer.rewritten_question?.trim();
  const items: { key: string; title: string; body: ReactNode }[] = [];
  if (answer.route) items.push({ key: 'route', title: t.route, body: <code className="details-code">{answer.route}</code> });
  if (rewritten && rewritten !== question.trim()) items.push({ key: 'rewritten', title: t.rewritten, body: <p>{rewritten}</p> });
  if (answer.sources.length > 0)
    items.push({
      key: 'sources',
      title: `${t.sources} (${answer.sources.length})`,
      body: (
        <ul className="source-list">
          {answer.sources.map((s, i) => (
            <li key={`${s.source_id}-${i}`}>
              <div className="source-name">{documentName(s.source_id)}</div>
              <div className="source-locator">
                {s.source_id} · {s.locator}
              </div>
              {s.snippet && <div className="source-snippet">{s.snippet}</div>}
            </li>
          ))}
        </ul>
      ),
    });
  if (answer.sql)
    items.push({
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
  if (items.length === 0) return null;
  return (
    <div className="details">
      <button type="button" className="details-link" aria-expanded={open} aria-controls={panel} onClick={() => setOpen((o) => !o)}>
        {open ? t.hideDetails : t.details}
        {open ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
      </button>
      <div id={panel} hidden={!open} className="details-panel">
        {open && (
          <dl>
            {items.map((item) => (
              <div key={item.key} className="details-item">
                <dt>{item.title}</dt>
                <dd>{item.body}</dd>
              </div>
            ))}
          </dl>
        )}
      </div>
    </div>
  );
}

function Feedback({ answer, persona, sessionId, t }: { answer: ChatAnswer; persona: string; sessionId: string; t: Texts }) {
  const [rating, setRating] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const [correction, setCorrection] = useState('');
  const [status, setStatus] = useState<{ kind: 'success' | 'error'; text: string } | null>(null);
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
      setStatus({ kind: 'error', text: `${t.notRecorded} (${(exc as Error).message})` });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="feedback">
      <IconButton
        label={t.good}
        kind={rating === 1 ? 'primary' : 'ghost'}
        size="sm"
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
        kind={rating === -1 ? 'primary' : 'ghost'}
        size="sm"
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
      {open && (
        <form
          style={{ width: '100%' }}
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
            maxCount={2000}
            enableCounter
            value={correction}
            onChange={(e) => setCorrection(e.target.value)}
          />
          <Button type="submit" size="sm" kind="secondary" disabled={busy || !correction.trim()} style={{ marginTop: '0.5rem' }}>
            {t.sendCorrection}
          </Button>
        </form>
      )}
      {status && (
        <div role="status" style={{ width: '100%' }}>
          <InlineNotification kind={status.kind} title={status.kind === 'success' ? t.feedback : t.feedbackFailed} subtitle={status.text} lowContrast hideCloseButton />
        </div>
      )}
    </div>
  );
}
