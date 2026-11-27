export const APP_NAME = "DAPSync";
export const APP_TAGLINE = "SD card & library companion for custom DAP firmware";

export function BrandLogo({ size = 32 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-label={`${APP_NAME} logo`}
      className="shrink-0 drop-shadow-[0_6px_16px_rgba(34,96,208,0.55)]"
    >
      <defs>
        <linearGradient id="dapsync-bg" x1="8" y1="6" x2="58" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#7CC4FF" />
          <stop offset="100%" stopColor="#2A65D8" />
        </linearGradient>
      </defs>
      <rect x="4" y="4" width="56" height="56" rx="16" fill="url(#dapsync-bg)" />
      <rect x="4.75" y="4.75" width="54.5" height="54.5" rx="15.25" stroke="white" strokeOpacity="0.28" strokeWidth="1.5" />
      {/* Click-wheel / disc */}
      <circle cx="32" cy="36" r="15" fill="#0E172B" fillOpacity="0.45" stroke="white" strokeOpacity="0.85" strokeWidth="2.5" />
      <circle cx="32" cy="36" r="5.5" fill="white" fillOpacity="0.92" />
      {/* Audio / sync wave bars above wheel */}
      <rect x="21" y="13" width="3.5" height="7" rx="1.75" fill="white" fillOpacity="0.85" />
      <rect x="27.25" y="10" width="3.5" height="10" rx="1.75" fill="white" />
      <rect x="33.5" y="12" width="3.5" height="8" rx="1.75" fill="white" fillOpacity="0.9" />
      <rect x="39.75" y="14" width="3.5" height="6" rx="1.75" fill="white" fillOpacity="0.75" />
    </svg>
  );
}
