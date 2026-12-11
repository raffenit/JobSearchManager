interface LogoProps {
  className?: string
}

/** Lineart suit jacket + tie mark for the header. */
export function Logo({ className = 'h-6 w-6' }: LogoProps) {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      {/* jacket silhouette: peaked lapels → shoulders → hem */}
      <path d="M10.5 6 L16 9.5 L21.5 6 L26.5 11 L25 26 H7 L5.5 11 Z" />
      {/* lapel folds back to the tie */}
      <path d="M16 9.5 L12.3 15 L14 16.5 L16 11.5" />
      <path d="M16 9.5 L19.7 15 L18 16.5 L16 11.5" />
      {/* tie knot + blade */}
      <path d="M14.4 10 H17.6 V11.7 H14.4 Z" />
      <path d="M15 11.7 L17 11.7 L17.4 21 L14.6 21 Z" />
    </svg>
  )
}
