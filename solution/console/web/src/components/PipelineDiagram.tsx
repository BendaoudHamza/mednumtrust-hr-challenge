// The pipeline as a diagram (SVG, Carbon styling): each stage with its p50 / p95 over the period; given a journey, the
// stages and links that one question went through are highlighted with its own duration and decision.
// All text is rendered by React as text nodes: nothing from the data is parsed as markup.
import { Select, SelectItem, Table, TableBody, TableCell, TableHead, TableHeader, TableRow, Tag } from '@carbon/react';
import { useState } from 'react';
import type { Diagram, Journey, StageId, StageStats } from '../api';
import { TEXTS, type Lang, type Texts } from '../i18n';

const W = 136; // node width
const H = 100; // node height
const COL = 150; // column pitch
const ROWS = [10, 136, 262]; // top of the three rows
const GAP = ROWS[0] + H + (ROWS[1] - ROWS[0] - H) / 2; // middle of the gap between the top and middle rows
const VIEW_W = 10 + 7 * COL + W + 10;
const VIEW_H = ROWS[2] + H + 10;

interface NodeMeta {
  col: number;
  row: number;
  title: Record<Lang, string[]>;
}

const NODES: Record<StageId, NodeMeta> = {
  normalize: { col: 0, row: 1, title: { fr: ['Normalisation'], en: ['Normalize'] } },
  input_guard: { col: 1, row: 1, title: { fr: ['Garde-fou', "d'entrée"], en: ['Input guard'] } },
  understanding: { col: 2, row: 1, title: { fr: ['Compréhension', '(+ mémoire)'], en: ['Understanding', '(+ memory)'] } },
  router: { col: 3, row: 1, title: { fr: ['Routeur'], en: ['Router'] } },
  nl2sql: { col: 4, row: 0, title: { fr: ['NL2SQL'], en: ['NL2SQL'] } },
  rag: { col: 4, row: 1, title: { fr: ['RAG'], en: ['RAG'] } },
  other: { col: 4, row: 2, title: { fr: ['Préciser /', 'refuser'], en: ['Clarify /', 'refuse'] } },
  database: { col: 5, row: 0, title: { fr: ['Base de données', '+ RLS'], en: ['Database', '+ RLS'] } },
  documents: { col: 5, row: 1, title: { fr: ['Documents'], en: ['Documents'] } },
  output_guard: { col: 6, row: 1, title: { fr: ['Garde-fou', 'de sortie'], en: ['Output guard'] } },
  answer: { col: 7, row: 1, title: { fr: ['Réponse'], en: ['Answer'] } },
};
const ORDER = Object.keys(NODES) as StageId[];

const x = (id: StageId) => 10 + NODES[id].col * COL;
const y = (id: StageId) => ROWS[NODES[id].row];
const mid = (id: StageId) => y(id) + H / 2;

// Links: the usual ones, then the detours (drawn only when a question took them).
const EDGES: { from: StageId; to: StageId; detour?: boolean }[] = [
  { from: 'normalize', to: 'input_guard' },
  { from: 'input_guard', to: 'understanding' },
  { from: 'understanding', to: 'router' },
  { from: 'router', to: 'nl2sql' },
  { from: 'router', to: 'rag' },
  { from: 'router', to: 'other' },
  { from: 'nl2sql', to: 'database' },
  { from: 'rag', to: 'documents' },
  { from: 'database', to: 'output_guard' },
  { from: 'documents', to: 'output_guard' },
  { from: 'other', to: 'output_guard' },
  { from: 'output_guard', to: 'answer' },
  { from: 'input_guard', to: 'other', detour: true },
  { from: 'nl2sql', to: 'output_guard', detour: true },
  { from: 'other', to: 'answer', detour: true },
];

function edgePath(from: StageId, to: StageId): string {
  if (from === 'input_guard' && to === 'other') {
    const sx = x(from) + W / 2;
    return `M ${sx} ${y(from) + H} V ${mid(to)} H ${x(to)}`;
  }
  if (from === 'nl2sql' && to === 'output_guard') {
    const sx = x(from) + W;
    return `M ${sx} ${mid(from)} H ${x('database') - 7} V ${GAP} H ${x(to) - 7} V ${mid(to)} H ${x(to)}`;
  }
  if (from === 'other' && to === 'answer') {
    return `M ${x(from) + W} ${mid(from)} H ${x(to) + W / 2} V ${y(to) + H}`;
  }
  const sx = x(from) + W;
  const tx = x(to);
  // Two columns apart (other -> output guard): turn just before the target, not through the box in between.
  const xm = tx - sx > COL ? tx - 7 : tx - (tx - sx) / 2;
  return `M ${sx} ${mid(from)} H ${xm} V ${mid(to)} H ${tx}`;
}

export function seconds(value: number | null | undefined): string {
  if (value === null || value === undefined) return '–';
  return value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${Math.round(value)} ms`;
}

function clip(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max - 1)}…`;
}

function Svg({ stats, journey, lang }: { stats: Diagram['stages']; journey?: Journey; lang: Lang }) {
  const t = TEXTS[lang];
  const steps = new Map((journey?.steps ?? []).map((s) => [s.node, s]));
  const label = journey ? t.diagramAlt(journey.steps.map((s) => NODES[s.node].title[lang].join(' ')).join(' → ')) : t.diagramAltAll;
  return (
    <svg className="pipeline-svg" viewBox={`0 0 ${VIEW_W} ${VIEW_H}`} role="img" aria-label={label}>
      <defs>
        <marker
          id={`arrow-${journey ? 'j' : 'a'}`}
          viewBox="0 0 8 8"
          refX="7"
          refY="4"
          markerWidth="8"
          markerHeight="8"
          markerUnits="userSpaceOnUse"
          orient="auto"
        >
          <path d="M0,0 L8,4 L0,8 z" className="pipeline-arrow" />
        </marker>
        <marker
          id={`arrow-${journey ? 'j' : 'a'}-on`}
          viewBox="0 0 8 8"
          refX="7"
          refY="4"
          markerWidth="9"
          markerHeight="9"
          markerUnits="userSpaceOnUse"
          orient="auto"
        >
          <path d="M0,0 L8,4 L0,8 z" className="pipeline-arrow on" />
        </marker>
      </defs>
      {EDGES.map((e) => {
        const lit = !!journey && steps.has(e.from) && steps.has(e.to);
        if (e.detour && !lit) return null;
        // A detour replaces the usual link when the stage in between was skipped.
        if (lit && e.from === 'nl2sql' && e.to === 'output_guard' && steps.has('database')) return null;
        if (lit && e.from === 'input_guard' && e.to === 'other' && steps.has('router')) return null;
        if (lit && e.from === 'other' && e.to === 'answer' && steps.has('output_guard')) return null;
        const dim = !!journey && !lit;
        return (
          <path
            key={`${e.from}-${e.to}`}
            d={edgePath(e.from, e.to)}
            className={`pipeline-edge${lit ? ' on' : ''}${dim ? ' dim' : ''}`}
            markerEnd={`url(#arrow-${journey ? 'j' : 'a'}${lit ? '-on' : ''})`}
          />
        );
      })}
      {ORDER.map((id) => {
        const s: StageStats | undefined = stats[id];
        const step = steps.get(id);
        const title = NODES[id].title[lang];
        const lit = !!journey && !!step;
        // Architecture: p50, p95, requests. Journey: this question's duration and decision.
        const lines = journey
          ? step
            ? [`${id === 'answer' ? `${t.total} ` : ''}${seconds(step.ms)}`, clip(step.decision, 21), '']
            : [t.notReached, '', '']
          : s && s.count
            ? [`p50 ${seconds(s.p50)}`, `p95 ${seconds(s.p95)}`, t.requestsThrough(s.count)]
            : ['–', '', ''];
        const [line1, line2, line3] = lines;
        return (
          <g
            key={id}
            className={`pipeline-node${lit ? ' on' : ''}${journey && !lit ? ' dim' : ''}`}
            transform={`translate(${x(id)} ${y(id)})`}
          >
            <title>{[title.join(' '), line1, step?.decision ?? line2, journey ? '' : line3].filter(Boolean).join(' · ')}</title>
            <rect width={W} height={H} />
            {title.map((line, i) => (
              <text key={i} x={10} y={20 + i * 15} className="pipeline-title">
                {line}
              </text>
            ))}
            <text x={10} y={58} className="pipeline-stat">
              {line1}
            </text>
            <text x={10} y={74} className={journey ? 'pipeline-note' : 'pipeline-stat'}>
              {line2}
            </text>
            <text x={10} y={90} className="pipeline-note">
              {line3}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function when(iso: string | null, locale: string): string {
  if (!iso) return '–';
  const d = new Date(iso);
  return d.toLocaleString(locale, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

const OUTCOME_TAG: Record<string, 'green' | 'red' | 'purple' | 'magenta' | 'gray'> = {
  answered: 'green',
  refused: 'red',
  clarification: 'purple',
  failure: 'magenta',
};

export function PipelineArchitecture({ diagram, lang }: { diagram: Diagram; lang: Lang }) {
  const t = TEXTS[lang];
  return (
    <figure className="card wide pipeline-card">
      <h2>{t.architecture}</h2>
      <p className="caption">{t.architectureCaption}</p>
      <div className="pipeline-scroll">
        <Svg stats={diagram.stages} lang={lang} />
      </div>
    </figure>
  );
}

export function QuestionJourney({ diagram, lang }: { diagram: Diagram; lang: Lang }) {
  const t: Texts = TEXTS[lang];
  const [index, setIndex] = useState(0);
  const journeys = diagram.journeys;
  const journey = journeys[Math.min(index, journeys.length - 1)];
  return (
    <section className="card wide pipeline-card" aria-labelledby="journey-title">
      <h2 id="journey-title">{t.journey}</h2>
      <p className="caption">{t.journeyCaption}</p>
      {!journey ? (
        <p className="empty-note">{t.noJourney}</p>
      ) : (
        <>
          <div className="journey-pick">
            <Select id="journey" labelText={t.pickQuestion} value={String(index)} onChange={(e) => setIndex(Number(e.target.value))}>
              {journeys.map((j, i) => (
                <SelectItem key={i} value={String(i)} text={`${when(j.time, t.locale)} · ${j.role} · ${clip(j.question, 70)}`} />
              ))}
            </Select>
            <div className="journey-tags">
              <Tag type="blue">{journey.role}</Tag>
              <Tag type="cool-gray">{journey.route}</Tag>
              <Tag type={OUTCOME_TAG[journey.outcome] ?? 'gray'}>{journey.outcome}</Tag>
              <Tag type="gray">
                {t.total} {seconds(journey.total_ms)}
              </Tag>
            </div>
          </div>
          <div className="pipeline-scroll">
            <Svg stats={diagram.stages} journey={journey} lang={lang} />
          </div>
          <Table size="sm" aria-label={t.journey} className="journey-table">
            <TableHead>
              <TableRow>
                <TableHeader>{t.stage}</TableHeader>
                <TableHeader>{t.duration}</TableHeader>
                <TableHeader>{t.decision}</TableHeader>
              </TableRow>
            </TableHead>
            <TableBody>
              {journey.steps.map((s) => (
                <TableRow key={s.node}>
                  <TableCell>{NODES[s.node]?.title[lang].join(' ') ?? s.node}</TableCell>
                  <TableCell>{seconds(s.ms)}</TableCell>
                  <TableCell>
                    <code className="details-code">{s.decision}</code>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </>
      )}
    </section>
  );
}
