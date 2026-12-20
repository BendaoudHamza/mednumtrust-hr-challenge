import { ComboChart, GroupedBarChart, LineChart, ScaleTypes, SimpleBarChart } from '@carbon/charts-react';
import {
  Accordion,
  AccordionItem,
  Button,
  DataTable,
  InlineLoading,
  InlineNotification,
  Select,
  SelectItem,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
  Tag,
  Tile,
  Toggle,
} from '@carbon/react';
import { ArrowDown, ArrowUp, CheckmarkFilled, ErrorFilled, InformationFilled, Renew, WarningAltFilled } from '@carbon/icons-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { getMetrics, type Chart, type MetricsPage, type TableData, type Tag as TagData, type Tile as TileData } from '../api';
import { scale } from '../colors';
import { PipelineArchitecture, QuestionJourney } from '../components/PipelineDiagram';
import { TEXTS, type Lang, type MonitoringPage, type Texts } from '../i18n';
import { translate } from '../labels';

const PERIODS = ['demo', '1 h', '24 h', '7 days', 'All'];
// "Since the demo started": a point in time kept in this browser only. The server leaves out the rows before it; no data
// is deleted. Automated runs (harness, red team, measurements) cannot be told apart in the monitoring views (no session
// id, user agent or header is exposed there), so this is how a jury sees only its own questions.
const DEMO_KEY = 'console-demo-start';

function demoStart(): string {
  let start = localStorage.getItem(DEMO_KEY);
  if (!start) {
    start = new Date().toISOString();
    localStorage.setItem(DEMO_KEY, start);
  }
  return start;
}
const REFRESH_MS = 30_000;

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any;

export default function MonitoringView({ page, lang }: { page: MonitoringPage; lang: Lang }) {
  const t = TEXTS[lang];
  const [period, setPeriod] = useState(() => sessionStorage.getItem('console-period') ?? '24 h');
  const [since, setSince] = useState<string | null>(() => (period === 'demo' ? demoStart() : null));
  const [auto, setAuto] = useState(true);
  const [data, setData] = useState<MetricsPage | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [updated, setUpdated] = useState<Date | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await getMetrics(page, period === 'demo' ? 'All' : period, period === 'demo' ? since : null);
      setData(body);
      setFailure(body.error ?? null);
      setUpdated(new Date());
    } catch (exc) {
      setFailure((exc as Error).message);
    } finally {
      setLoading(false);
    }
  }, [page, period, since]);

  useEffect(() => {
    heading.current?.focus();
  }, [page]);

  useEffect(() => {
    void load();
    if (!auto) return undefined;
    const timer = window.setInterval(() => void load(), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [load, auto]);

  return (
    <section aria-labelledby="page-title">
      <div className="page-head">
        <div>
          <h1 id="page-title" ref={heading} tabIndex={-1}>
            {t.pages[page]}
          </h1>
          <p>{t.intro[page]}</p>
        </div>
        <div className="controls">
          <Select
            id="period"
            labelText={t.period}
            value={period}
            onChange={(e) => {
              setPeriod(e.target.value);
              setSince(e.target.value === 'demo' ? demoStart() : null);
              sessionStorage.setItem('console-period', e.target.value);
            }}
          >
            {PERIODS.map((p) => (
              <SelectItem key={p} value={p} text={t.periods[p] ?? p} />
            ))}
          </Select>
          {period === 'demo' && (
            <Button
              kind="tertiary"
              size="md"
              onClick={() => {
                const now = new Date().toISOString();
                localStorage.setItem(DEMO_KEY, now);
                setSince(now);
              }}
            >
              {t.demoRestart}
            </Button>
          )}
          <Toggle id="auto-refresh" labelText={t.autoRefresh} toggled={auto} onToggle={setAuto} size="sm" />
          <Button kind="ghost" size="md" renderIcon={Renew} onClick={() => void load()} disabled={loading}>
            {t.refresh}
          </Button>
        </div>
      </div>
      <div aria-live="polite" className="empty-note" style={{ marginBottom: '1rem' }}>
        {loading ? <InlineLoading description={t.reading} /> : updated ? t.updated(updated.toLocaleTimeString(t.locale)) : null}
      </div>
      {period === 'demo' && since && <p className="demo-since">{t.demoSince(new Date(since).toLocaleString(t.locale))}</p>}
      {failure && <InlineNotification kind="error" title={t.unavailable} subtitle={t.cannotRead(failure)} lowContrast hideCloseButton />}
      {data && !data.error && data.empty && (
        <InlineNotification
          kind="info"
          title={t.nothing}
          subtitle={data.message ? translate(data.message, lang) : t.nothingPeriod}
          lowContrast
          hideCloseButton
        />
      )}
      {data && !data.empty && <PageBody data={data} lang={lang} />}
    </section>
  );
}

function PageBody({ data, lang }: { data: MetricsPage; lang: Lang }) {
  const t = TEXTS[lang];
  const details = data.details;
  const hasDetails = !!details && details.tags.length + details.tiles.length + details.charts.length + details.tables.length > 0;
  return (
    <>
      {data.diagram && <PipelineArchitecture diagram={data.diagram} lang={lang} />}
      {data.headline && <p className="headline">{data.headline}</p>}
      <Blocks tags={data.tags} tiles={data.tiles} charts={data.charts} tables={data.tables} lang={lang} />
      {data.diagram && <QuestionJourney diagram={data.diagram} lang={lang} />}
      {hasDetails && details && (
        <Accordion className="tech-details" align="start">
          <AccordionItem title={t.technicalDetails}>
            <Blocks tags={details.tags} tiles={details.tiles} charts={details.charts} tables={details.tables} lang={lang} />
          </AccordionItem>
        </Accordion>
      )}
    </>
  );
}

function Blocks({
  tags,
  tiles,
  charts,
  tables,
  lang,
}: {
  tags: TagData[];
  tiles: TileData[];
  charts: Chart[];
  tables: TableData[];
  lang: Lang;
}) {
  const t = TEXTS[lang];
  return (
    <>
      {tags.length > 0 && (
        <div className="tags" aria-label={t.status}>
          {tags.map((x) => (
            <StatusTag key={x.text} tag={x} lang={lang} />
          ))}
        </div>
      )}
      {tiles.length > 0 && (
        <div className="tiles">
          {tiles.map((x) => (
            <Kpi key={x.label} tile={x} lang={lang} />
          ))}
        </div>
      )}
      {charts.length > 0 && (
        <div className="cards">
          {charts.map((c) => (
            <ChartCard key={c.id} chart={c} t={t} lang={lang} />
          ))}
        </div>
      )}
      {tables.map((x) => (
        <TableCard key={x.id} table={x} t={t} lang={lang} />
      ))}
    </>
  );
}

const TAG: Record<TagData['kind'], { type: Any; icon: Any }> = {
  success: { type: 'green', icon: CheckmarkFilled },
  warning: { type: 'warm-gray', icon: WarningAltFilled },
  error: { type: 'red', icon: ErrorFilled },
  info: { type: 'blue', icon: InformationFilled },
  neutral: { type: 'gray', icon: InformationFilled },
};

function StatusTag({ tag, lang }: { tag: TagData; lang: Lang }) {
  const style = TAG[tag.kind] ?? TAG.neutral;
  return (
    <Tag type={style.type} renderIcon={style.icon} size="md">
      {translate(tag.text, lang)}
    </Tag>
  );
}

function Kpi({ tile, lang }: { tile: TileData; lang: Lang }) {
  const Arrow = tile.arrow === 'up' ? ArrowUp : tile.arrow === 'down' ? ArrowDown : null;
  return (
    <Tile className="kpi" title={tile.help ? translate(tile.help, lang) : undefined}>
      <div className="kpi-label">{translate(tile.label, lang)}</div>
      <div className="kpi-value">
        {tile.value}
        {Arrow && (
          <span className="kpi-arrow" role="img" aria-label={tile.arrow === 'up' ? 'en hausse' : 'en baisse'}>
            <Arrow size={16} />
          </span>
        )}
      </div>
      {tile.target && <div className="kpi-target">{tile.target}</div>}
      {tile.status && <StatusTag tag={tile.status} lang={lang} />}
      {tile.delta && <div className="kpi-delta">{translate(tile.delta, lang)}</div>}
      {tile.help && <div className="cds--visually-hidden">{translate(tile.help, lang)}</div>}
    </Tile>
  );
}

const COMMON = {
  theme: 'g10' as Any,
  toolbar: { enabled: false },
  animations: false,
  accessibility: { svgAriaLabel: '' },
};

function chartOptions(chart: Chart, lang: Lang): Any {
  const groups = Array.from(new Set(chart.data.map((r) => r.group)));
  const colors = { scale: scale(groups) };
  const unit = translate(chart.unit ?? '', lang);
  const BASE = { ...COMMON, locale: { code: lang === 'fr' ? 'fr-FR' : 'en-GB' } };
  switch (chart.kind) {
    case 'bars':
      return {
        ...BASE,
        height: `${Math.max(140, 48 + 30 * groups.length)}px`,
        legend: { enabled: false },
        color: colors,
        axes: {
          left: { mapsTo: 'group', scaleType: ScaleTypes.LABELS, truncation: { type: 'none' }, domain: [...groups].reverse() },
          bottom: { mapsTo: 'value', title: unit },
        },
        accessibility: { svgAriaLabel: chart.alt },
      };
    case 'grouped_bars': {
      const order = Array.from(new Set(chart.data.map((r) => translate(r.key, lang))));
      const keys = order.length;
      return {
        ...BASE,
        height: `${Math.max(220, 70 + 44 * keys)}px`,
        color: colors,
        axes: {
          left: { mapsTo: 'key', scaleType: ScaleTypes.LABELS, truncation: { type: 'none' }, domain: [...order].reverse() },
          bottom: { mapsTo: 'value', title: unit },
        },
        accessibility: { svgAriaLabel: chart.alt },
      };
    }
    case 'combo': {
      const [bar, line] = groups;
      return {
        ...BASE,
        height: '300px',
        color: colors,
        legend: { alignment: 'center', truncation: { type: 'none' } },
        // Each axis reads its own field, so the seconds line gets its own scale instead of the request counts'.
        axes: {
          bottom: { mapsTo: 'key', scaleType: ScaleTypes.LABELS },
          left: { mapsTo: 'value', title: bar, correspondingDatasets: [bar] },
          right: { mapsTo: 'seconds', title: line, correspondingDatasets: [line] },
        },
        comboChartTypes: [
          { type: 'simple-bar', correspondingDatasets: [bar] },
          { type: 'line', options: { points: { enabled: true, radius: 3 } }, correspondingDatasets: [line] },
        ],
        accessibility: { svgAriaLabel: chart.alt },
      };
    }
    case 'time_bars':
    case 'time_line':
      return {
        ...BASE,
        height: '260px',
        legend: { enabled: false },
        color: colors,
        axes: {
          bottom: { mapsTo: 'date', scaleType: ScaleTypes.TIME },
          left: { mapsTo: 'value', title: unit },
        },
        points: { enabled: chart.data.length < 40 },
        accessibility: { svgAriaLabel: chart.alt },
      };
  }
}

function ChartCard({ chart, t, lang }: { chart: Chart; t: Texts; lang: Lang }) {
  const wide = chart.kind === 'grouped_bars' || chart.kind === 'combo';
  const options = chartOptions(chart, lang);
  // In a combo chart the second series is the line (as chartOptions reads it).
  const comboLine = Array.from(new Set(chart.data.map((r) => r.group)))[1];
  // Stage names are labels (translated); groups keep their name, so each series keeps its color.
  const rows: Any[] =
    chart.kind === 'time_bars' || chart.kind === 'time_line'
      ? chart.data.filter((r) => r.value !== null).map((r) => ({ group: r.group, date: new Date(r.key), value: r.value }))
      : chart.kind === 'grouped_bars'
        ? chart.data.map((r) => ({ ...r, key: translate(r.key, lang) }))
        : chart.kind === 'combo'
          ? chart.data
              .filter((r) => r.value !== null)
              .map((r) => (r.group === comboLine ? { group: r.group, key: r.key, seconds: r.value } : r))
          : chart.data;
  return (
    <figure className={`card${wide ? ' wide' : ''}`} aria-label={chart.alt}>
      <h2>{translate(chart.title, lang)}</h2>
      {chart.caption && <p className="caption">{translate(chart.caption, lang)}</p>}
      {rows.length === 0 ? (
        <p className="empty-note">{t.nothingPeriod}</p>
      ) : chart.kind === 'bars' || chart.kind === 'time_bars' ? (
        <SimpleBarChart data={rows} options={options} />
      ) : chart.kind === 'combo' ? (
        <ComboChart data={rows} options={options} />
      ) : chart.kind === 'grouped_bars' ? (
        <GroupedBarChart data={rows} options={options} />
      ) : (
        <LineChart data={rows} options={options} />
      )}
      <figcaption className="cds--visually-hidden">{chart.alt}</figcaption>
    </figure>
  );
}

function shown(value: unknown): string {
  if (value === null || value === undefined || value === '') return '–';
  return String(value);
}

function TableCard({ table, t, lang }: { table: TableData; t: Texts; lang: Lang }) {
  const title = translate(table.title, lang);
  const headers = table.columns.map((c) => ({ key: c.key, header: translate(c.header, lang) }));
  // The stage column holds labels; every other cell is data and is shown as it came.
  const rows = table.rows.map((r, i) => ({
    id: `${table.id}-${i}`,
    ...Object.fromEntries(table.columns.map((c) => [c.key, c.key === 'stage' ? translate(shown(r[c.key]), lang) : shown(r[c.key])])),
  }));
  return (
    <div className="card wide" style={{ marginBottom: '1rem' }}>
      {table.caption && <p className="caption">{translate(table.caption, lang)}</p>}
      {rows.length === 0 ? (
        <>
          <h2>{title}</h2>
          <p className="empty-note">{t.nothingPeriod}</p>
        </>
      ) : (
        <DataTable rows={rows} headers={headers} size="sm" isSortable>
          {({ rows: shownRows, headers, getTableProps, getHeaderProps, getRowProps, getTableContainerProps }: Any) => (
            <TableContainer title={title} {...getTableContainerProps()}>
              <Table {...getTableProps()} aria-label={title}>
                <TableHead>
                  <TableRow>
                    {headers.map((h: Any) => {
                      const { key, ...props } = getHeaderProps({ header: h });
                      return (
                        <TableHeader key={key} {...props}>
                          {h.header}
                        </TableHeader>
                      );
                    })}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {shownRows.map((row: Any) => {
                    const { key, ...props } = getRowProps({ row });
                    return (
                      <TableRow key={key} {...props}>
                        {row.cells.map((cell: Any) => (
                          <TableCell key={cell.id}>{cell.value}</TableCell>
                        ))}
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </DataTable>
      )}
    </div>
  );
}
