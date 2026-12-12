import { ReactNode, useEffect, useMemo, useState } from 'react';
import { api } from '../utils/colour';
import {
  AnalysisDocument,
  AnalysisSnapshot,
  labText,
  lchText,
  num,
  RankingRow,
  signed,
  TextureBlock,
} from '../utils/colourAnalysis';
import { analysisImageUrl, InspectionRecord } from '../utils/inspections';
import './ColourAnalysisPanel.css';

const PIXEL_CLASS_LABEL: Record<string, string> = {
  usedForColourAndGrain: 'Used for colour and grain',
  usedBlueSaturated: 'Used, blue saturated (colour approximate)',
  edgeMargin: 'Edge margin (colour only, not grain)',
  excludedGreenRedSaturated: 'Excluded: green / red saturated',
  glare: 'Glare (2+ channels saturated)',
  dark: 'Dark',
};

const CAMERA_FIELDS: [string, string][] = [
  ['exposureUs', 'Exposure (µs)'],
  ['exposureAuto', 'Exposure auto'],
  ['gainDb', 'Gain (dB)'],
  ['gainAuto', 'Gain auto'],
  ['balanceWhiteAuto', 'White balance auto'],
  ['gamma', 'Gamma'],
  ['blackLevel', 'Black level'],
  ['fps', 'Frame rate'],
];

export function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="analysis-section">
      <h3>
        {title}
        {hint ? <small>{hint}</small> : null}
      </h3>
      {children}
    </section>
  );
}

export function Swatch({ hex }: { hex?: string }) {
  return hex ? <span className="analysis-swatch" style={{ background: hex }} title={hex} /> : null;
}

export function Pairs({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="analysis-pairs">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Bands({ block }: { block: TextureBlock }) {
  return (
    <table className="analysis-table">
      <thead>
        <tr>
          <th>Scale (σ px)</th>
          {block.bands.map((band) => (
            <th key={band.scale}>{band.scale}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>Texture (grey levels)</td>
          {block.bands.map((band) => (
            <td key={band.scale}>{num(band.std, 3)}</td>
          ))}
        </tr>
      </tbody>
    </table>
  );
}

function Comparison({ snapshot }: { snapshot: AnalysisSnapshot }) {
  const measured = snapshot.colour?.measured;
  const master: RankingRow | undefined = snapshot.match?.ranking?.[0];
  if (!measured) {
    return <p className="analysis-note">The colour could not be measured on this frame (see the reason above and the pixel check below).</p>;
  }
  if (!master) {
    return (
      <>
        <Pairs rows={[['Lab', labText(measured.lab)], ['LCH', lchText(measured.lch)], ['Hex', <><Swatch hex={measured.hex} /> {measured.hex}</>]]} />
        <p className="analysis-note">There was no active master colour to compare with.</p>
      </>
    );
  }
  const rows: [string, number, number, number][] = [
    ['L  lightness', measured.lab.L, master.lab.L, master.dL],
    ['a', measured.lab.a, master.lab.a, measured.lab.a - master.lab.a],
    ['b', measured.lab.b, master.lab.b, measured.lab.b - master.lab.b],
    ['C  chroma', measured.lch.C, master.lch.C, master.dC],
    ['h  hue angle (°)', measured.lch.h, master.lch.h, master.dh],
  ];
  return (
    <table className="analysis-table analysis-table--compare">
      <thead>
        <tr>
          <th />
          <th>Measured</th>
          <th>Master · {master.name}</th>
          <th>Difference</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([label, a, b, d]) => (
          <tr key={label}>
            <td>{label}</td>
            <td>{num(a)}</td>
            <td>{num(b)}</td>
            <td>{signed(d)}</td>
          </tr>
        ))}
        <tr>
          <td>Hex</td>
          <td>
            <Swatch hex={measured.hex} /> {measured.hex}
          </td>
          <td>
            <Swatch hex={master.hex} /> {master.hex}
          </td>
          <td />
        </tr>
        <tr>
          <td>H*  visual hue difference</td>
          <td />
          <td />
          <td>{signed(master.dH)}</td>
        </tr>
        <tr className="analysis-table__total">
          <td>ΔE00  (used for the match)</td>
          <td />
          <td>tolerance {num(master.toleranceUsed, 1)}</td>
          <td>
            {num(master.deltaE00)} {master.within ? '✓' : '✗'}
          </td>
        </tr>
      </tbody>
    </table>
  );
}

function Ranking({ rows }: { rows: RankingRow[] }) {
  if (!rows.length) return <p className="analysis-note">No active master colours were used.</p>;
  return (
    <table className="analysis-table">
      <thead>
        <tr>
          <th>Master</th>
          <th>Hex</th>
          <th>L</th>
          <th>a</th>
          <th>b</th>
          <th>ΔE00</th>
          <th>ΔL</th>
          <th>ΔC</th>
          <th>ΔH*</th>
          <th>Δh°</th>
          <th>Tol.</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id || row.name}>
            <td>{row.name}</td>
            <td>
              <Swatch hex={row.hex} />
            </td>
            <td>{num(row.lab.L, 1)}</td>
            <td>{num(row.lab.a, 1)}</td>
            <td>{num(row.lab.b, 1)}</td>
            <td>{num(row.deltaE00)}</td>
            <td>{signed(row.dL)}</td>
            <td>{signed(row.dC)}</td>
            <td>{signed(row.dH)}</td>
            <td>{signed(row.dh, 1)}</td>
            <td>{num(row.toleranceUsed, 1)}</td>
            <td>{row.within ? '✓' : ''}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Details({ snapshot }: { snapshot: AnalysisSnapshot }) {
  const texture = snapshot.texture;
  const stats = snapshot.colour?.stats;
  const pixels = snapshot.pixels;
  const frame = snapshot.frame;
  const camera = frame?.camera?.current ?? {};
  const decisionText = texture?.decision ? texture.decision.toUpperCase() : '–';
  return (
    <>
      <div className="analysis-grid">
        <Section title="Colour: measured against the nearest master" hint="differences are measured minus master">
          <Comparison snapshot={snapshot} />
        </Section>
        <Section
          title="Finish (grain + Validity)"
          hint="Pearl needs enough flakes and enough Validity green (used for grain); otherwise Candy"
        >
          <Pairs
            rows={[
              ['Decision', <b>{decisionText}</b>],
              ['Grain', num(texture?.grain, 3)],
              ['Flake density min', num(texture?.flakeDensityMin, 1)],
              [
                'Flakes counted',
                texture?.flakes
                  ? `${texture.flakes.flakeCount} (${num(texture.flakes.flakeDensityPer10k)} per 10k px)`
                  : '–',
              ],
              [
                'Fine flakes / 10k',
                texture?.flakes?.flakeDensityFinePer10k != null
                  ? num(texture.flakes.flakeDensityFinePer10k)
                  : '–',
              ],
              [
                'Validity grain % / min',
                texture?.validityGate
                  ? `${num(texture.validityGate.usedForGrainPct, 1)} / ${num(texture.validityGate.minPct, 0)}${
                      texture.validityGate.passed ? ' (pass)' : ' (block Pearl)'
                    }`
                  : `${num(pixels?.usedForGrainPct, 1)} / –`,
              ],
              ['Validity status', texture?.validityGate?.status ?? pixels?.validity ?? '–'],
              ['Estimator', texture?.estimator ?? '–'],
              ['Kurtosis (3 = pure noise)', num(texture?.circle.kurtosis, 2)],
              ['Flake contrast', num(texture?.flakes?.contrast)],
              ['Pixel noise σ', num(texture?.flakes?.noiseSigma, 3)],
              ['Surround grain (ring around circle)', num(snapshot.surround?.grain, 3)],
              ['Surround kurtosis', num(snapshot.surround?.kurtosis, 2)],
              ['Surround vs circle ΔE00', num(snapshot.surround?.deltaE00ToCircle)],
            ]}
          />
        </Section>
      </div>

      <Section title="All master colours, nearest first" hint="each one compared with the measured colour">
        <Ranking rows={snapshot.match?.ranking ?? []} />
        {snapshot.match?.note ? <p className="analysis-note">{snapshot.match.note}</p> : null}
      </Section>

      <div className="analysis-grid">
        <Section title="Spread of the measured pixels" hint="how uniform the paint looked">
          <Pairs
            rows={[
              ['Lab median', stats?.labMedian ? labText({ L: stats.labMedian[0], a: stats.labMedian[1], b: stats.labMedian[2] }) : '–'],
              ['Lab mean', stats?.labMean ? labText({ L: stats.labMean[0], a: stats.labMean[1], b: stats.labMean[2] }) : '–'],
              ['Lab std (L a b)', stats?.labStd ? stats.labStd.map((v) => num(v, 2)).join('  ') : '–'],
              ['Chroma std', num(stats?.chromaStd, 2)],
              ['RGB median', stats?.rgbMedian ? stats.rgbMedian.map((v) => num(v, 0)).join('  ') : '–'],
              ['RGB std', stats?.rgbStd ? stats.rgbStd.map((v) => num(v, 2)).join('  ') : '–'],
            ]}
          />
        </Section>
        <Section title="Pixels in the circle" hint="what each pixel was used for">
          <Pairs
            rows={[
              ...Object.entries(pixels?.classesPct ?? {}).map(([key, value]): [string, ReactNode] => [
                PIXEL_CLASS_LABEL[key] ?? key,
                `${num(value, 1)} %`,
              ]),
              ['Saturated blue / green / red', pixels ? ['blue', 'green', 'red'].map((c) => `${num(pixels.saturatedPct[c], 0)}%`).join(' / ') : '–'],
              ['Usable for colour', `${num(pixels?.usedForColourPct, 1)} %`],
              ['Used for grain', `${num(pixels?.usedForGrainPct, 1)} %`],
            ]}
          />
        </Section>
      </div>

      <div className="analysis-grid">
        <Section title="Texture by scale" hint="circle, and the ring around it as reference">
          {texture ? <Bands block={texture.circle} /> : null}
          {snapshot.surround ? <Bands block={snapshot.surround} /> : null}
        </Section>
        <Section title="Capture">
          <Pairs
            rows={[
              ['Frame', frame ? `${frame.width} × ${frame.height}` : '–'],
              ['Whole-frame brightness', frame ? `mean ${num(frame.brightness.meanGrey, 0)}, p99 ${num(frame.brightness.p99, 0)}, clipped ${num(frame.brightness.clippedPct, 2)} %` : '–'],
              ['Circle', snapshot.circle ? `x ${snapshot.circle.cx}  y ${snapshot.circle.cy}  r ${snapshot.circle.r} px (${snapshot.circle.areaPx} px²)` : '–'],
              ['Position / source', `${snapshot.position || '–'} / ${snapshot.source || '–'}`],
              ['Camera', [frame?.camera?.model, frame?.camera?.serialNumber].filter(Boolean).join(' ') || '–'],
              ...CAMERA_FIELDS.filter(([key]) => camera[key] !== undefined && camera[key] !== null).map(([key, label]): [string, ReactNode] => [
                label,
                String(camera[key]),
              ]),
              ['Algorithm version', String(snapshot.algorithmVersion ?? '–')],
              ['Processing time', snapshot.timings ? `${snapshot.durationMs} ms (measure ${snapshot.timings.measureMs}, pictures ${snapshot.timings.imagesMs}, details ${snapshot.timings.detailsMs})` : '–'],
            ]}
          />
        </Section>
      </div>

      <Section title="Settings and masters used for this run" hint="exactly what was in force, so the result can be reproduced">
        <details>
          <summary>Settings</summary>
          <pre className="analysis-json">{JSON.stringify(snapshot.settingsUsed ?? {}, null, 2)}</pre>
        </details>
        <details>
          <summary>Master colours ({snapshot.mastersUsed?.length ?? 0})</summary>
          <pre className="analysis-json">{JSON.stringify(snapshot.mastersUsed ?? [], null, 2)}</pre>
        </details>
      </Section>
    </>
  );
}

interface Props {
  record: InspectionRecord;
  token: string;
}

/**
 * Everything the colour check measured on the frame of one inspection, for debugging and tuning: pictures,
 * measured colour against every master, finish (grain), pixels, capture, settings. Loads when shown, follows
 * re-runs of the check, and offers the earlier runs and a JSON download.
 */
export function ColourAnalysisPanel({ record, token }: Props) {
  const [data, setData] = useState<AnalysisDocument | null>(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<number | null>(null);
  const version = record.result?.recheckedAt ?? '';

  useEffect(() => {
    let cancelled = false;
    setData(null);
    setError('');
    setSelected(null);
    api<AnalysisDocument>(token, `/api/colour/analysis-data/${encodeURIComponent(record.id)}`)
      .then((doc) => !cancelled && setData(doc))
      .catch((err) => !cancelled && setError(err instanceof Error ? err.message : 'Could not load the analysis'));
    return () => {
      cancelled = true;
    };
  }, [record.id, token, version]);

  const runs = useMemo(() => {
    if (!data) return [];
    return [
      ...data.revisions.map((run, index) => ({ index, snapshot: run.analysis, when: run.analysis.updatedAt ?? run.replacedAt })),
      { index: data.revision, snapshot: data as AnalysisSnapshot, when: data.updatedAt ?? '' },
    ];
  }, [data]);
  const current = data ? (selected ?? data.revision) : 0;
  const run = runs.find((item) => item.index === current);
  const time = (iso: string) => (iso ? new Date(iso).toLocaleString() : '');

  function download() {
    if (!data) return;
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `colour-analysis_${record.vin}_${record.id}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }

  const imageOptions = (kind: 'analysis' | 'crop') => ({ kind, revision: current, version });
  const snapshot = run?.snapshot;
  return (
    <div className="analysis-panel">
      <div className="analysis-toolbar">
        {runs.length > 1 ? (
          <select value={current} onChange={(event) => setSelected(Number(event.target.value))} aria-label="Run to show">
            {runs.map((item) => (
              <option key={item.index} value={item.index}>
                {item.index === data?.revision ? 'Latest run' : `Run ${item.index + 1}`} · {time(item.when)}
              </option>
            ))}
          </select>
        ) : null}
        <button type="button" className="analysis-button" disabled={!data} onClick={download} title="All stored numbers of this inspection, including earlier runs, as a JSON file">
          Download debug JSON
        </button>
      </div>

      {error ? (
        <p className="analysis-note">
          {error}. Inspections checked before the analysis was kept have no details; use “Re-run colour check” to create them.
        </p>
      ) : null}
      {!data && !error ? <p className="analysis-note">Loading…</p> : null}
      {snapshot ? (
        <>
          <div className="analysis-summary">
            <span className={`analysis-status analysis-status--${snapshot.status ?? 'fail'}`}>{(snapshot.status ?? '').toUpperCase()}</span>
            <span>
              Finish <b>{snapshot.texture?.decision ?? '–'}</b>
            </span>
            <span>
              Colour <b>{snapshot.match?.name || 'No match'}</b> ({snapshot.match?.status ?? '–'})
            </span>
            {snapshot.reason ? <span className="analysis-summary__reason">{snapshot.reason}</span> : null}
          </div>

          <div className="analysis-images">
            {snapshot.images?.analysisStrip ? (
              <a href={analysisImageUrl(record.id, token, imageOptions('analysis'))} target="_blank" rel="noreferrer">
                <img src={analysisImageUrl(record.id, token, imageOptions('analysis'))} alt="Paint, grain and validity pictures of the circle" />
                <small>Paint · Grain (what the finish is measured on) · Validity (what each pixel was used for)</small>
              </a>
            ) : null}
            {snapshot.images?.circleCrop ? (
              <a href={analysisImageUrl(record.id, token, imageOptions('crop'))} target="_blank" rel="noreferrer">
                <img src={analysisImageUrl(record.id, token, imageOptions('crop'))} alt="Raw crop of the measured circle" />
                <small>Raw circle crop, full resolution (lossless)</small>
              </a>
            ) : null}
          </div>

          <Details snapshot={snapshot} />
        </>
      ) : null}
    </div>
  );
}
