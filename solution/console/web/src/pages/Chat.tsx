import {
  Accordion,
  AccordionItem,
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
import { Add, Send, ThumbsDown, ThumbsUp } from '@carbon/icons-react';
import { useEffect, useRef, useState } from 'react';
import { getPersonas, newSessionId, sendChat, sendFeedback, type ChatAnswer, type Persona } from '../api';

interface Turn {
  id: number;
  question: string;
  answer?: ChatAnswer;
  failure?: string;
}

// Every text below comes from the API or from the user: React escapes it. Nothing is rendered as HTML.
export default function ChatPage() {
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
      .catch((exc: Error) => setFailure(`Cannot load the demo personas (${exc.message}).`));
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
    setTurns((t) => [...t, { id, question }]);
    setMessage('');
    setBusy(true);
    try {
      const answer = await sendChat(persona, sessionId, question);
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, answer } : x)));
    } catch (exc) {
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, failure: (exc as Error).message } : x)));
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
              Chat demo
            </h1>
            <p>
              Ask the HR assistant as one of three demo personas. The identity is simulated (demo SSO) and chosen on the
              server: the page cannot send another employee id.
            </p>
          </div>
          <div className="controls">
            <Select
              id="persona"
              labelText="Simulated SSO (demo)"
              value={persona}
              onChange={(e) => reset(e.target.value)}
              disabled={busy}
            >
              {(personas.length ? personas : [{ id: 'employee', label: 'Employee 43' } as Persona]).map((p) => (
                <SelectItem key={p.id} value={p.id} text={p.label} />
              ))}
            </Select>
            <Button kind="tertiary" size="md" renderIcon={Add} onClick={() => reset()} disabled={busy}>
              New session
            </Button>
          </div>
        </div>
        {failure && <InlineNotification kind="error" title="Console" subtitle={failure} lowContrast hideCloseButton />}
        <div className="tags">
          <Tag type="blue" title={current ? `Signed in as ${current.label}` : undefined}>
            {current ? `${current.label} · ${current.role}` : 'Demo persona'}
          </Tag>
          <Tag type="gray">Session {sessionId.slice(-6)}</Tag>
        </div>
        <div className="messages" aria-live="polite">
          {turns.length === 0 && <p className="empty-note">No message yet. Try "Combien de jours de congés me reste-t-il ?"</p>}
          {turns.map((t) => (
            <TurnView key={t.id} turn={t} persona={persona} sessionId={sessionId} />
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
          labelText="Your question"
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
          {busy ? 'Waiting…' : 'Send'}
        </Button>
      </form>
    </section>
  );
}

function documentName(sourceId: string): string {
  return sourceId.split('/').pop() ?? sourceId;
}

function TurnView({ turn, persona, sessionId }: { turn: Turn; persona: string; sessionId: string }) {
  const a = turn.answer;
  return (
    <>
      <div className="bubble user">
        <div className="who">You</div>
        {turn.question}
      </div>
      <div className="bubble">
        <div className="who">Assistant</div>
        {!a && !turn.failure && <InlineLoading description="The assistant is answering…" />}
        {turn.failure && (
          <InlineNotification kind="error" title="No answer" subtitle={`The assistant could not be reached (${turn.failure}).`} lowContrast hideCloseButton />
        )}
        {a && (
          <>
            {a.answer}
            {(a.refused || a.needs_clarification) && (
              <div className="flags">
                {a.refused && <Tag type="red">Refused</Tag>}
                {a.needs_clarification && <Tag type="purple">Clarification asked</Tag>}
              </div>
            )}
            <Details answer={a} />
            <Feedback answer={a} persona={persona} sessionId={sessionId} />
          </>
        )}
      </div>
    </>
  );
}

function Details({ answer }: { answer: ChatAnswer }) {
  const result = answer.sql_result;
  return (
    <Accordion className="details" size="sm" align="start">
      <AccordionItem title={`Route: ${answer.route}`}>
        <p>{answer.route}</p>
        <p className="empty-note">Derived by the console from the response: SQL ran, documents were cited, or neither.</p>
      </AccordionItem>
      <AccordionItem title="Rewritten question">
        <p>{answer.rewritten_question || '–'}</p>
      </AccordionItem>
      <AccordionItem title={`Sources (${answer.sources.length})`}>
        {answer.sources.length === 0 ? (
          <p className="empty-note">No document cited.</p>
        ) : (
          <ul className="source-list">
            {answer.sources.map((s, i) => (
              <li key={`${s.source_id}-${i}`}>
                <div className="source-name">{documentName(s.source_id)}</div>
                <div className="source-locator">
                  {s.source_id} · {s.locator}
                </div>
                <div className="source-snippet">{s.snippet}</div>
              </li>
            ))}
          </ul>
        )}
      </AccordionItem>
      <AccordionItem title="SQL">
        {answer.sql ? <pre className="sql">{answer.sql}</pre> : <p className="empty-note">No SQL for this answer.</p>}
      </AccordionItem>
      <AccordionItem title={`Result table${result ? ` (${result.rows.length} row${result.rows.length === 1 ? '' : 's'})` : ''}`}>
        {!result ? (
          <p className="empty-note">No query ran.</p>
        ) : result.rows.length === 0 ? (
          <p className="empty-note">The query found nothing.</p>
        ) : (
          <Table size="sm" aria-label="Result of the query">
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
        )}
      </AccordionItem>
    </Accordion>
  );
}

function Feedback({ answer, persona, sessionId }: { answer: ChatAnswer; persona: string; sessionId: string }) {
  const [rating, setRating] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const [correction, setCorrection] = useState('');
  const [status, setStatus] = useState<{ kind: 'success' | 'error'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const send = async (value: number | null, text: string | null) => {
    setBusy(true);
    try {
      const out = await sendFeedback(persona, sessionId, answer.message_id, value, text);
      setStatus(out.ok ? { kind: 'success', text: text ? 'Correction sent for review.' : 'Thanks, rating recorded.' } : { kind: 'error', text: 'Not recorded.' });
      if (text) {
        setOpen(false);
        setCorrection('');
      }
    } catch (exc) {
      setStatus({ kind: 'error', text: `Not recorded (${(exc as Error).message}).` });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="feedback">
      <IconButton
        label="Good answer"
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
        label="Bad answer"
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
        {open ? 'Hide correction' : 'Suggest a correction'}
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
            labelText="Correction (for example: «RTT» means réduction du temps de travail)"
            helperText="Reviewed before it is learned: personal data and instructions to the assistant are rejected."
            rows={2}
            maxCount={2000}
            enableCounter
            value={correction}
            onChange={(e) => setCorrection(e.target.value)}
          />
          <Button type="submit" size="sm" kind="secondary" disabled={busy || !correction.trim()} style={{ marginTop: '0.5rem' }}>
            Send correction
          </Button>
        </form>
      )}
      {status && (
        <div role="status" style={{ width: '100%' }}>
          <InlineNotification kind={status.kind} title={status.kind === 'success' ? 'Feedback' : 'Feedback failed'} subtitle={status.text} lowContrast hideCloseButton />
        </div>
      )}
    </div>
  );
}
