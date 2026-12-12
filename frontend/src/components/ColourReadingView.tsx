import { ReactNode } from 'react';
import { ColourReading, formatLab, LegendItem } from '../utils/colour';
import { InspectionResult } from '../utils/inspections';

export interface Evaluation {
  status: 'pass' | 'fail';
  result: InspectionResult;
}

interface Props {
  reading: ColourReading;
  images: { paint: string | null; grain: string | null; validity: string | null };
  legend: LegendItem[];
  grainThreshold: number;
  evaluation?: Evaluation | null;
  /** Shown right under the result, e.g. the "add to master colours" form. */
  actions?: ReactNode;
}

export function ValidityBadge({ status }: { status: 'OK' | 'WARNING' | 'FAIL' }) {
  return <span className={`colour-badge colour-badge--${status.toLowerCase()}`}>Glare check {status}</span>;
}

/** What the test panel shows after a measurement: result, match, glare check and the three pictures. */
export function ColourReadingView({ reading, images: _images, legend: _legend, grainThreshold: _grainThreshold, evaluation, actions }: Props) {
  const { match } = reading;
  const hasFinish = Boolean(reading.finish);
  const pearl = reading.sparkle === true;
  const rois = reading.rois ?? [];
  const validRois = rois.filter((r) => r.good).length;

  return (
    <div className="colour-reading">
      {evaluation ? (
        <div className={`colour-verdict colour-verdict--${evaluation.status}`}>
          <b>{evaluation.status === 'pass' ? 'PASS' : 'FAIL'}</b>
          <span>{evaluation.result.reason || 'Colour and finish match what was expected'}</span>
        </div>
      ) : null}

      {reading.ok ? (
        <div className="colour-reading__main">
          <span className="colour-reading__swatch" style={{ background: reading.hex ?? undefined }} />
          <div>
            {hasFinish ? (
              <div className={`colour-reading__finish colour-reading__finish--${pearl ? 'pearl' : 'candy'}`}>
                {pearl ? 'PEARL' : 'CANDY'}
              </div>
            ) : (
              <div className="colour-reading__finish colour-reading__finish--none">
                {match.status === 'MATCH' ? 'MATCH' : match.status === 'NO MATCH' ? 'NO MATCH' : 'COLOUR MEASURED'}
              </div>
            )}
            <div className="colour-reading__name">
              {match.status === 'MATCH' || match.status === 'AMBIGUOUS'
                ? match.name
                : match.status === 'NO MATCH'
                  ? 'No master colour within tolerance'
                  : 'No master colours to compare with'}
            </div>
            <div className="colour-reading__numbers">
              Lab {formatLab(reading.lab)} · {reading.hex}
              {rois.length ? ` · Valid ROIs ${validRois}/${rois.length}` : ''}
              {hasFinish ? (
                <>
                  <br />
                  Finish: {reading.finish} (fine {reading.flakeDensityFine?.toFixed(1) ?? '0.0'} / coarse{' '}
                  {reading.flakeDensity?.toFixed(1) ?? '0.0'} per 10k px)
                </>
              ) : null}
              {match.candidates.length ? (
                <>
                  <br />
                  ΔE00 to best master: {match.deltaE.toFixed(2)} (tolerance {match.tolerance}) ·{' '}
                  {match.candidates.map((c) => `${c.name} ${c.deltaE.toFixed(2)}`).join(', ')}
                </>
              ) : null}
            </div>
          </div>
        </div>
      ) : (
        <div className="colour-reading__main">
          <div>
            <div className="colour-reading__finish colour-reading__finish--none">NO READING</div>
            <div className="colour-reading__name">{reading.message}</div>
          </div>
        </div>
      )}
      {match.note ? <p className="colour-reading__note">{match.note}</p> : null}
      {reading.warning ? <p className="colour-reading__note colour-reading__note--warn">WARNING: {reading.warning}</p> : null}
      {actions}

      {rois.length > 0 ? (
        <table className="colour-form__circles" style={{ width: '100%', marginTop: 10, color: '#1f2937' }}>
          <thead>
            <tr>
              <th>ROI</th>
              <th>L*, a*, b*</th>
              <th>Glare</th>
              <th>Fine /10k</th>
              <th>Coarse /10k</th>
              <th>Noise σ</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody style={{ color: '#1f2937' }}>
            {rois.map((r, i) => (
              <tr key={i}>
                <td style={{ color: '#1f2937' }}>ROI {i + 1}</td>
                <td style={{ color: '#1f2937' }}>{r.lab ? formatLab(r.lab) : '—'}</td>
                <td style={{ color: '#1f2937' }}>{r.glarePct.toFixed(1)}%</td>
                <td style={{ color: '#1f2937' }}>{r.good ? r.fineFlakes.toFixed(1) : '—'}</td>
                <td style={{ color: '#1f2937' }}>{r.good && r.coarseFlakes !== undefined ? r.coarseFlakes.toFixed(1) : '—'}</td>
                <td style={{ color: '#1f2937' }}>{r.good && r.noiseSigma !== undefined ? r.noiseSigma.toFixed(2) : '—'}</td>
                <td style={{ color: r.good ? '#1b8a3d' : '#c62828', fontWeight: 600 }}>{r.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </div>
  );
}
