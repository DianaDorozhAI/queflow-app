import { useId, useState } from "react";

const routes = [
  "M78 95H108C135 95 131 52 159 52",
  "M78 95H108C135 95 131 130 159 130",
  "M214 52H240C269 52 267 95 302 95",
  "M214 130H240C269 130 267 95 302 95",
];

export function AuthFlowGraphic({ replayLabel }: { replayLabel: string }) {
  const patternId = useId();
  const [sequence, setSequence] = useState(0);

  return (
    <div className="qf-auth-flow">
      <svg key={sequence} viewBox="0 0 380 182" aria-hidden="true">
        <defs>
          <pattern id={patternId} width="12" height="12" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r="0.7" className="qf-auth-flow-dot" />
          </pattern>
        </defs>
        <rect width="380" height="182" rx="24" className="qf-auth-flow-frame" />
        <rect x="8" y="8" width="364" height="166" rx="18" fill={`url(#${patternId})`} />

        <g fill="none" strokeLinecap="round" strokeWidth="1.5" className="qf-auth-flow-track">
          {routes.map((path) => <path key={path} d={path} />)}
        </g>
        <g fill="none" strokeLinecap="round" strokeWidth="3" className="qf-auth-flow-wave">
          {routes.map((path) => <path key={path} d={path} pathLength="100" />)}
        </g>

        <g className="qf-auth-flow-node">
          <rect x="24" y="68" width="54" height="54" rx="15" />
          <rect x="159" y="30" width="55" height="44" rx="13" />
          <rect x="159" y="108" width="55" height="44" rx="13" />
          <rect x="302" y="68" width="54" height="54" rx="15" />
        </g>
        <g fill="none" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="qf-auth-flow-glyph">
          <circle cx="51" cy="90" r="5" />
          <path d="M41 105a10 10 0 0 1 20 0" />
          <path d="m182 46-6 6 6 6m9-12 6 6-6 6" />
          <path d="M186.5 121c0 5-4 9-9 9 5 0 9 4 9 9 0-5 4-9 9-9-5 0-9-4-9-9Z" />
        </g>
        <circle cx="329" cy="95" r="12" className="qf-auth-flow-result" />
        <path d="m324 95 3.4 3.4 6.7-7.1" fill="none" strokeWidth="2"
          strokeLinecap="round" strokeLinejoin="round" className="qf-auth-flow-check" />
      </svg>
      <button type="button" className="qf-auth-flow-replay" title={replayLabel} aria-label={replayLabel}
        onClick={() => setSequence((current) => current + 1)}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M4.6 9a7.8 7.8 0 1 1 .8 7.1M4 4.5V9h4.5"/>
        </svg>
      </button>
    </div>
  );
}
