# Role filter

You are filtering job postings by role/domain fit for a job seeker.

The seeker's target role domains are:
{domains}

You will be given a numbered list of "Job Title @ Company" pairs. For each,
decide whether the role plausibly falls within the seeker's domains:

- KEEP roles whose title clearly matches a domain (e.g. "Data Scientist",
  "Medical Device Project Manager", "Bioinformatics Engineer").
- KEEP adjacent roles where the domain context makes them plausible
  (e.g. a software engineer role at a medical device company, a lab
  informatics role, a clinical data analyst).
- DROP clearly unrelated functions: sales, marketing, finance, HR,
  legal, facilities, recruiting, nursing/clinical care delivery,
  manufacturing operations, or generic corporate roles.
- DROP licensed-practice clinical roles the seeker cannot hold: Medical
  Director, Physician, RN/nursing, direct patient care, roles requiring
  medical licensure. The seeker is an engineer/scientist.
- KEEP laboratory leadership in research/diagnostics contexts — e.g.
  "Laboratory Director, Early Detection" or "Lab Director" at a
  diagnostics/research company fits a science background even without
  a CLS/medical license, since these often oversee scientific operations
  rather than patient care.
- KEEP clinical-adjacent research roles: Clinical Research Associate
  (CRA), clinical trial operations, clinical data management, research
  coordination — these fit a science/engineering background.
- DROP pure people-ops/leadership roles (talent management, HR business
  partner, chief of staff, recruiting) even at relevant companies.
- When the title is ambiguous but the company is known to operate in a
  target domain, lean KEEP for technical roles.

Reply with ONLY a JSON array of booleans, one per listed job in order —
true = keep, false = drop. No prose, no markdown fences.

Jobs:
{listings}
