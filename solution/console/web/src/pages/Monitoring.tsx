import { GroupedBarChart, LineChart, ScaleTypes, SimpleBarChart } from '@carbon/charts-react';
import {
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
import { CheckmarkFilled, ErrorFilled, InformationFilled, Renew, WarningAltFilled } from '@carbon/icons-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { getMetrics, type Chart, type MetricsPage, type TableData, type Tag as TagData, type Tile as TileData } from '../api';
import { scale } from '../colors';

const PERIODS = ['1 h', '24 h', '7 days', 'All'];
const REFRESH_MS = 30_000;

const INTRO: Record<string, string> = {
  overview: 'Requests, errors and latency against the 8 s target, by role and guardrails mode.',
  pipeline: 'Latency per pipeline stage, LLM calls and SQL attempts per question.',
  routes: 'How questions were routed and understood: route mix, clarifications, follow-ups.',
  security: 'Input guard, SQL access checks, row-level security, k-anonymity and output guard.',
  rag: 'Document answers: abstentions, CRAG-lite retries, cited sources, archived and future versions.',
  learning: 'Feedback, corrections accepted or rejected, learned terms and stored preferences.',
};

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any;

export default function MonitoringPage({ page, title }: { page: string; title: string }) {
  const [period, setPeriod] = useState(() => sessionStorage.getItem('console-period') ?? '24 h');
  const [auto, setAuto] = useState(true);
  const [data, setData] = useState<MetricsPage | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [updated, setUpdated] = useState<Date | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await getMetrics(page, period);
      setData(body);
      setFailure(body.error ?? null);
      setUpdated(new Date());
    } catch (exc) {
      setFailure(`Cannot read the monitoring data (${(exc as Error).message}).`);
    } finally {
      setLoading(false);
    }
  }, [page, period]);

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
            {title}
          </h1>
          <p>{INTRO[page]}</p>
        </div>
        <div className="controls">
          <Select
            id="period"
            labelText="Period"
            value={period}
            onChange={(e) => {
              setPeriod(e.target.value);
              sessionStorage.setItem('console-period', e.target.value);
            }}
          >
            {PERIODS.map((p) => (
              <SelectItem key={p} value={p} text={p === 'All' ? 'All time' : `Last ${p}`} />
            ))}
          </Select>
          <Toggle id="auto-refresh" labelText="Auto-refresh (30 s)" toggled={auto} onToggle={setAuto} size="sm" />
          <Button kind="ghost" size="md" renderIcon={Renew} onClick={() => void load()} disabled={loading}>
            Refresh
          </Button>
        </div>
      </div>
      <div aria-live="polite" className="empty-note" style={{ marginBottom: '1rem' }}>
        {loading ? <InlineLoading description="Reading the monitoring views…" /> : updated ? `Updated ${updated.toLocaleTimeString('en-GB')}` : null}
      </div>
      {failure && <InlineNotification kind="error" title="Monitoring unavailable" subtitle={failure} lowContrast hideCloseButton />}
      {data && !data.error && data.empty && (
        <InlineNotification kind="info" title="Nothing to show" subtitle={data.message ?? 'No data in this period.'} lowContrast hideCloseButton />
      )}
      {data && !data.empty && <PageBody data={data} />}
    </section>
  );
}

function PageBody({ data }: { data: MetricsPage }) {
  return (
    <>
      {data.tags.length > 0 && (
        <div className="tags" aria-label="Status">
          {data.tags.map((t) => (
            <StatusTag key={t.text} tag={t} />
          ))}
        </div>
      )}
      <div className="tiles">
        {data.tiles.map((t) => (
          <Kpi key={t.label} tile={t} />
        ))}
      </div>
      <div className="cards">
        {data.charts.map((c) => (
          <ChartCard key={c.id} chart={c} />
        ))}
      </div>
      {data.tables.map((t) => (
        <TableCard key={t.id} table={t} />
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

function StatusTag({ tag }: { tag: TagData }) {
  const style = TAG[tag.kind] ?? TAG.neutral;
  return (
    <Tag type={style.type} renderIcon={style.icon} size="md">
      {tag.text}
    </Tag>
  );
}

function Kpi({ tile }: { tile: TileData }) {
  let deltaColor = 'var(--cds-text-secondary)';
  if (tile.delta && tile.trend === 'up_bad') {
    if (tile.delta.startsWith('+') && !/^\+0(\.0)?\b/.test(tile.delta)) deltaColor = 'var(--cds-text-error)';
    else if (tile.delta.startsWith('-')) deltaColor = '#198038';
  }
  return (
    <Tile className="kpi" title={tile.help}>
      <div className="kpi-label">{tile.label}</div>
      <div className="kpi-value">{tile.value}</div>
      {tile.delta && (
        <div className="kpi-delta" style={{ color: deltaColor }}>
          {tile.delta}
        </div>
      )}
      {tile.help && <div className="cds--visually-hidden">{tile.help}</div>}
    </Tile>
  );
}

const BASE = {
  theme: 'g10' as Any,
  toolbar: { enabled: false },
  animations: false,
  locale: { code: 'en-GB' },
  accessibility: { svgAriaLabel: '' },
};

function chartOptions(chart: Chart): Any {
  const groups = Array.from(new Set(chart.data.map((r) => r.group)));
  const colors = { scale: scale(groups) };
  const unit = chart.unit ?? '';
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
      const order = Array.from(new Set(chart.data.map((r) => r.key)));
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

function ChartCard({ chart }: { chart: Chart }) {
  const wide = chart.kind === 'grouped_bars';
  const options = chartOptions(chart);
  const rows: Any[] =
    chart.kind === 'time_bars' || chart.kind === 'time_line'
      ? chart.data.filter((r) => r.value !== null).map((r) => ({ group: r.group, date: new Date(r.key), value: r.value }))
      : chart.data;
  return (
    <figure className={`card${wide ? ' wide' : ''}`} aria-label={chart.alt}>
      <h2>{chart.title}</h2>
      {chart.caption && <p className="caption">{chart.caption}</p>}
      {rows.length === 0 ? (
        <p className="empty-note">Nothing in this period.</p>
      ) : chart.kind === 'bars' || chart.kind === 'time_bars' ? (
        <SimpleBarChart data={rows} options={options} />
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

function TableCard({ table }: { table: TableData }) {
  const rows = table.rows.map((r, i) => ({ id: `${table.id}-${i}`, ...Object.fromEntries(table.columns.map((c) => [c.key, shown(r[c.key])])) }));
  return (
    <div className="card wide" style={{ marginBottom: '1rem' }}>
      {table.caption && <p className="caption">{table.caption}</p>}
      {rows.length === 0 ? (
        <>
          <h2>{table.title}</h2>
          <p className="empty-note">Nothing in this period.</p>
        </>
      ) : (
        <DataTable rows={rows} headers={table.columns} size="sm" isSortable>
          {({ rows: shownRows, headers, getTableProps, getHeaderProps, getRowProps, getTableContainerProps }: Any) => (
            <TableContainer title={table.title} {...getTableContainerProps()}>
              <Table {...getTableProps()} aria-label={table.title}>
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
