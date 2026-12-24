/** Grey shapes where the page will be, so that nothing jumps when it comes. */
export default function Loading() {
  return (
    <div role="status" aria-label="Loading" className="grid animate-pulse gap-6">
      <div className="bg-raised h-7 w-48 rounded-lg" />
      <div className="bg-raised h-28 rounded-xl" />
      <div className="bg-raised h-80 rounded-xl" />
    </div>
  );
}
