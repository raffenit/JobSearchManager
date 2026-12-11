"""Job-source adapters.

Each adapter handles one career-platform family (Workday, Greenhouse, Lever,
…). Adapters detect whether a careers URL belongs to their platform and can
fetch the org's current openings as normalized JobPosting records. All
adapters use plain HTTP — these platforms expose the same JSON/RSS feeds
their public career pages call.
"""
