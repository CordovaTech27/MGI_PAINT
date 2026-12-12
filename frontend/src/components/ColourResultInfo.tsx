import { useState } from 'react';
import { labText, lchText, signed } from '../utils/colourAnalysis';
import { analysisImageUrl, InspectionRecord } from '../utils/inspections';
import { ValidityBadge } from './ColourReadingView';
import '../pages/ColourSetup.css';

interface Props {
  record: InspectionRecord | null;
  token: string | null;
  /** Show the saved paint | grain | validity picture. */
  showImage?: boolean;
}

/** Colour check details of an inspection: numbers, glare check, why it failed, and the saved picture. */
export function ColourResultInfo({ record, token, showImage = true }: Props) {
  const [broken, setBroken] = useState<string | null>(null);
  if (!record) return null;
  const result = record.result;

  if (!result) {
    return record.status === 'pending' && record.image ? (
      <div className="colour-result">
        <span className="colour-result__pending">Checking colour…</span>
      </div>
    ) : null;
  }

  const hasImage = Boolean(result.analysisImage) && token && broken !== record.id;
  return (
    <div className="colour-result">
      <div className="colour-result__line">
        {result.deltaE !== null && result.deltaE !== undefined ? (
          <span>
            ΔE {result.deltaE.toFixed(2)}
            {result.tolerance ? ` / ${result.tolerance}` : ''}
          </span>
        ) : null}
        {result.grain !== null && result.grain !== undefined ? <span>grain {result.grain.toFixed(2)}</span> : null}
        {result.position ? <span>{result.position}</span> : null}
        {result.validity?.status ? <ValidityBadge status={result.validity.status} /> : null}
      </div>
      {result.measured ? (
        <div className="colour-result__line">
          <span title="Measured colour in Lab">{labText(result.measured.lab)}</span>
          <span title="The same colour as lightness, chroma and hue angle">{lchText(result.measured.lch)}</span>
        </div>
      ) : null}
      {result.delta && result.master ? (
        <div className="colour-result__line" title="Measured minus the nearest master colour">
          <span>vs {result.master.name}</span>
          <span>ΔL {signed(result.delta.L)}</span>
          <span>ΔC {signed(result.delta.C)}</span>
          <span>ΔH {signed(result.delta.H)}</span>
          <span>Δh {signed(result.delta.h, 1)}°</span>
        </div>
      ) : null}
      {result.reason ? <p className="colour-result__reason">{result.reason}</p> : null}
      {result.warning ? <p className="colour-result__note">{result.warning}</p> : null}
      {showImage && hasImage && token ? (
        <img
          className="colour-result__image"
          src={analysisImageUrl(record.id, token, { version: result.recheckedAt })}
          alt="Paint, grain and glare check of the measured circle"
          onError={() => setBroken(record.id)}
        />
      ) : null}
    </div>
  );
}
