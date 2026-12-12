# Location filter

You are filtering job postings by location for a job seeker.

The seeker's target locations are:
{target}

You will be given a JSON array of location strings from job postings. For
each one, decide whether the seeker's target makes this location plausible:

- Fully remote / "Remote - US" / remote with no state restriction: KEEP.
- Remote restricted to a specific state: KEEP only if that state is part
  of the seeker's target area; otherwise DROP.
- Onsite or hybrid: KEEP only if the location is inside the seeker's
  target metro area or state.
- Ambiguous strings (e.g. "2 Locations", a bare city name): KEEP only if
  you recognize it as inside the target area; DROP if it is clearly
  elsewhere or you cannot place it.
- Empty or "Location not listed": these are not in your input; ignore.

Reply with ONLY a JSON array of booleans, one per input location, in the
same order — true = keep, false = drop. No prose, no markdown fences.

Locations:
{locations}
