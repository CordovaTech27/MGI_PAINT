import { FormEvent, KeyboardEvent, useCallback, useEffect, useMemo, useState } from 'react';
import { InspectionDetailsModal } from '../components/InspectionDetailsModal';
import { PageBackground } from '../components/PageBackground';
import { useAuth } from '../context/AuthContext';
import {
  EMPTY_COUNTS,
  InspectionCounts,
  InspectionRecord,
  InspectionStatus,
  inspectionColourLabel,
  inspectionImageUrl,
  inspectionStatusLabel,
  inspectionStatusTone,
  inspectionType,
  isProcessedWithoutScanning,
  isRoofWithoutColourCheck,
  isSingleToneRoofNotApplicable,
  masterMatchBadge,
  parseInspectionPage,
  sourceLabel,
  typeLabel,
} from '../utils/inspections';
import './HomePage.css';
import './ReportsPage.css';

const PAGE_SIZE = 60;

type ResultFilter = 'all' | InspectionStatus;

interface Filters {
  from: string;
  to: string;
  result: ResultFilter;
  colour: string;
  type: string;
  model: string;
  vin: string;
}

const RESULT_OPTIONS: { value: ResultFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'pass', label: 'Pass' },
  { value: 'fail', label: 'Fail' },
  { value: 'unscanned', label: 'Crossed without scanning' },
  { value: 'pending', label: 'Pending' },
];

function localDate(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function defaultFilters(): Filters {
  const today = new Date();
  return {
    from: localDate(new Date(today.getFullYear(), today.getMonth(), 1)),
    to: localDate(today),
    result: 'all',
    colour: 'all',
    type: 'all',
    model: 'all',
    vin: '',
  };
}

function query(filters: Filters, offset: number): string {
  const params = new URLSearchParams({ result: filters.result, offset: String(offset), limit: String(PAGE_SIZE) });
  if (filters.from) params.set('from', filters.from);
  if (filters.to) params.set('to', filters.to);
  if (filters.colour && filters.colour !== 'all') params.set('colour', filters.colour);
  if (filters.type && filters.type !== 'all') params.set('type', filters.type);
  if (filters.model && filters.model !== 'all') params.set('model', filters.model);
  if (filters.vin.trim()) params.set('vin', filters.vin.trim());
  return params.toString();
}

const dayFormat = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
const timeFormat = new Intl.DateTimeFormat(undefined, {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
});

function groupByDay(items: InspectionRecord[]): { day: string; items: InspectionRecord[] }[] {
  const groups: { day: string; items: InspectionRecord[] }[] = [];
  items.forEach((item) => {
    const day = dayFormat.format(new Date(item.triggeredAt));
    const last = groups[groups.length - 1];
    if (last?.day === day) last.items.push(item);
    else groups.push({ day, items: [item] });
  });
  return groups;
}

function expectedText(record: InspectionRecord): string {
  return record.colour || '—';
}

function cardMeta(record: InspectionRecord): string {
  const kind = inspectionType(record);
  const model = typeof record.details?.model === 'string' ? record.details.model.trim() : '';
  return [model || null, kind ? typeLabel(kind) : null, timeFormat.format(new Date(record.triggeredAt)), sourceLabel(record.source)]
    .filter(Boolean)
    .join(' · ');
}

function Tile({ label, value, tone }: { label: string; value: string | null | undefined; tone?: 'accent' }) {
  return (
    <div className="report-card__tile">
      <span className="report-card__tile-label">{label}</span>
      <span className={`report-card__tile-value${tone ? ` report-card__tile-value--${tone}` : ''}`}>{value || '—'}</span>
    </div>
  );
}

function ReportCard({
  record,
  token,
  onOpen,
}: {
  record: InspectionRecord;
  token: string;
  onOpen: (record: InspectionRecord) => void;
}) {
  const [broken, setBroken] = useState(false);
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      onOpen(record);
    }
  };
  return (
    <article
      className="report-card"
      role="button"
      tabIndex={0}
      onClick={() => onOpen(record)}
      onKeyDown={onKeyDown}
      title="Open the full details"
    >
      <div className="report-card__image">
        {record.image && !broken ? (
          <img
            src={inspectionImageUrl(record.id, 'thumb', token)}
            alt={`Capture for ${record.vin}`}
            loading="lazy"
            onError={() => setBroken(true)}
          />
        ) : (
          <span className="report-card__no-image">{record.captureError ?? 'Image not available'}</span>
        )}
        <span className="report-card__vin">{record.vin}</span>
      </div>
        <span className={`report-card__status report-card__status--${inspectionStatusTone(record)}`}>
          {inspectionStatusLabel(record)}
        </span>
      <div className="report-card__tiles">
        <Tile
          label="Colour"
          value={
            isRoofWithoutColourCheck(record)
              ? null
              : record.result?.colour
                ? `${inspectionColourLabel(record) ?? record.result.colour}${
                    !isProcessedWithoutScanning(record) &&
                    !isSingleToneRoofNotApplicable(record) &&
                    masterMatchBadge(record.result)
                      ? ` · ${masterMatchBadge(record.result) === 'pass' ? 'PASS' : 'FAIL'}`
                      : ''
                  }`
                : null
          }
        />
      </div>
      <span className="report-card__expected">Expected · {expectedText(record)}</span>
      {isProcessedWithoutScanning(record) || isSingleToneRoofNotApplicable(record) ? null : record.result?.reason ? (
        <span className="report-card__reason" title={record.result.reason}>
          {record.result.reason}
        </span>
      ) : null}
      <span className="report-card__time">{cardMeta(record)}</span>
    </article>
  );
}

function SummaryTile({ label, value, tone }: { label: string; value: number; tone?: 'pass' | 'fail' | 'pending' }) {
  return (
    <div className={`glass-panel reports-summary__tile${tone ? ` reports-summary__tile--${tone}` : ''}`}>
      <span className="reports-summary__label">{label}</span>
      <span className="reports-summary__value">{value}</span>
    </div>
  );
}

export function ReportsPage() {
  const { token } = useAuth();
  const [draft, setDraft] = useState<Filters>(defaultFilters);
  const [applied, setApplied] = useState<Filters>(draft);
  const [items, setItems] = useState<InspectionRecord[]>([]);
  const [counts, setCounts] = useState<InspectionCounts>(EMPTY_COUNTS);
  const [colours, setColours] = useState<string[]>([]);
  const [types, setTypes] = useState<string[]>([]);
  const [models, setModels] = useState<string[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [viewing, setViewing] = useState<InspectionRecord | null>(null);

  const load = useCallback(
    async (filters: Filters, offset: number) => {
      if (!token) return;
      setLoading(true);
      setError('');
      try {
        const res = await fetch(`/api/inspections?${query(filters, offset)}`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || 'Could not load reports');
        const page = parseInspectionPage(data);
        setItems((current) => (offset ? [...current, ...page.items] : page.items));
        setCounts(page.counts);
        setHasMore(page.hasMore);
        setColours(page.colours);
        setTypes(page.types);
        setModels(page.models);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load reports');
        if (!offset) setItems([]);
      } finally {
        setLoading(false);
      }
    },
    [token],
  );

  useEffect(() => {
    void load(applied, 0);
  }, [applied, load]);

  const applyFilter = (event: FormEvent) => {
    event.preventDefault();
    setApplied({ ...draft });
  };

  const groups = useMemo(() => groupByDay(items), [items]);
  const closeViewer = useCallback(() => setViewing(null), []);
  const updateRecord = useCallback((record: InspectionRecord) => {
    setItems((current) => current.map((item) => (item.id === record.id ? record : item)));
    setViewing(record);
  }, []);

  return (
    <PageBackground>
      <div className="reports">
        <form className="glass-panel reports-filters" onSubmit={applyFilter}>
          <label className="reports-filters__field">
            <span>From date</span>
            <input
              type="date"
              value={draft.from}
              max={draft.to || undefined}
              onChange={(event) => setDraft({ ...draft, from: event.target.value })}
            />
          </label>
          <label className="reports-filters__field">
            <span>To date</span>
            <input
              type="date"
              value={draft.to}
              min={draft.from || undefined}
              onChange={(event) => setDraft({ ...draft, to: event.target.value })}
            />
          </label>
          <label className="reports-filters__field">
            <span>Result</span>
            <select
              value={draft.result}
              onChange={(event) => setDraft({ ...draft, result: event.target.value as ResultFilter })}
            >
              {RESULT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label className="reports-filters__field">
            <span>Type</span>
            <select value={draft.type} onChange={(event) => setDraft({ ...draft, type: event.target.value })}>
              <option value="all">All</option>
              {types.map((panelType) => (
                <option key={panelType} value={panelType}>
                  {typeLabel(panelType)}
                </option>
              ))}
            </select>
          </label>
          <label className="reports-filters__field">
            <span>Model</span>
            <select value={draft.model} onChange={(event) => setDraft({ ...draft, model: event.target.value })}>
              <option value="all">All</option>
              {models.map((model) => (
                <option key={model} value={model}>
                  {model}
                </option>
              ))}
            </select>
          </label>
          <label className="reports-filters__field">
            <span>Colour</span>
            <select
              value={draft.colour}
              onChange={(event) => setDraft({ ...draft, colour: event.target.value })}
            >
              <option value="all">All</option>
              {colours.map((colour) => (
                <option key={colour} value={colour}>
                  {colour}
                </option>
              ))}
            </select>
          </label>
          <label className="reports-filters__field">
            <span>TraceID</span>
            <input
              type="search"
              value={draft.vin}
              placeholder="Any"
              maxLength={40}
              onChange={(event) => setDraft({ ...draft, vin: event.target.value })}
            />
          </label>
          <button type="submit" className="reports-filters__apply" disabled={loading}>
            Apply filter
          </button>
        </form>

        <div className="reports-summary">
          <SummaryTile label="Total" value={counts.total} />
          <SummaryTile label="Pass" value={counts.pass} tone="pass" />
          <SummaryTile label="Fail" value={counts.fail} tone="fail" />
          <SummaryTile label="Crossed without scanning" value={counts.unscanned} />
          <SummaryTile label="Pending" value={counts.pending} tone="pending" />
        </div>

        <section className="glass-panel reports-results">
          {error ? <p className="reports-results__message reports-results__message--error">{error}</p> : null}
          {!error && !loading && items.length === 0 ? (
            <p className="reports-results__message">No inspections in this period</p>
          ) : null}
          {groups.map((group) => (
            <div key={group.day} className="reports-day">
              <h2 className="reports-day__header">
                <span>{group.day}</span>
                <span className="reports-day__count">{group.items.length}</span>
              </h2>
              <div className="reports-day__grid">
                {group.items.map((record) => (
                  <ReportCard key={record.id} record={record} token={token ?? ''} onOpen={setViewing} />
                ))}
              </div>
            </div>
          ))}
          {hasMore ? (
            <button
              type="button"
              className="reports-results__more"
              disabled={loading}
              onClick={() => void load(applied, items.length)}
            >
              {loading ? 'Loading…' : 'Load more'}
            </button>
          ) : loading && items.length === 0 ? (
            <p className="reports-results__message">Loading…</p>
          ) : null}
        </section>
      </div>

      {viewing && token ? (
        <InspectionDetailsModal record={viewing} token={token} onClose={closeViewer} onRechecked={updateRecord} />
      ) : null}
    </PageBackground>
  );
}
