export function JobsView() {
  return (
    <div className="flex flex-col gap-4 p-6">
      <h2 className="text-lg font-semibold">Job listings</h2>
      <div className="rounded-xl border border-dashed border-neutral-800 p-8 text-center text-neutral-400">
        <p>Scraped listings will appear here once board integrations are wired up.</p>
        <p className="mt-1 text-xs">Indeed and LinkedIn scrapers are planned — see PLAN.md.</p>
      </div>
    </div>
  )
}
