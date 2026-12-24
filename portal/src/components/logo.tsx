export function Logo({ size = 24 }: { size?: number }) {
  return (
    <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden="true">
      <path
        fill="#d32f3f"
        d="M16 9c-7.500-3-13 1.500-13 8.500C3 24.500 8.500 30 16 30s13-5.500 13-12.500C29 10.500 23.500 6 16 9Z"
      />
      <path
        fill="#2f8a4c"
        d="M16 9.500c-1.500-2-4-3-7-2.500 1.500-2 4-2.700 6-1.700L15.500 2h2l-.3 3.400c2-1 4.500-.4 5.800 1.600-3-.5-5.500.5-7 2.500Z"
      />
    </svg>
  );
}
