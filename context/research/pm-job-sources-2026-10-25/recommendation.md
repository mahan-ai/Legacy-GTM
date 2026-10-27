**Answer: Indeed has the highest coverage, not LinkedIn, so your "if LinkedIn is highest, go ahead" doesn't apply. My recommendation is to use Indeed and LinkedIn together. Across our samples that found 40 of 41 firms that were hiring, for under $0.05 per batch.**

**Where PM firms post leasing jobs**
- **Indeed comes first.** Firms post there for free. Indeed also copies jobs from their careers pages and from their payroll and HR hiring software, such as Paylocity, ADP and Paycom.
- **LinkedIn comes second.** Its free listings only come in from hiring software LinkedIn has approved, so many small firms never show up.
- **The firm's own careers page is the most complete, but it's hard to use.** Only 25 of 78 firms have hiring software we can read. Plain careers pages show no dates.
- **Nothing else adds coverage.**
  - Glassdoor copies Indeed.
  - Google Jobs leaves Indeed out.
  - Apartment-association boards and NARPM are tiny.
  - Facebook Jobs no longer exists.
  - Craigslist is the one blind spot, mostly single hires at very small firms.

**Coverage on our firms (firms with a leasing role posted in the last 30 days)**
- **120-firm sample:** Indeed found 27 of 30 (90%), LinkedIn 18 of 30 (60%), and both together 30 of 30.
- **25-firm sample:** Indeed found 4 of 4, LinkedIn 1 of 4.
- **7-firm sample:** LinkedIn found 5 of 7, Indeed 3 of 7, and both together 6 of 7.
  - This is the only sample that favours LinkedIn, and it is the smallest.
  - These firms were picked because they already had roles on their own site.
  - Indeed got only plain name searches here, so its 3 is probably too low.
- **All three samples combined:** Indeed 34 of 41 (83%), LinkedIn 24 of 41 (59%), both together 40 of 41 (98%).
- **How common the signal is:** 27 of 60 firms (45%) at 51-250 staff, but only 3 of 60 (5%) at 11-50. H2 is a hook for 51-250 firms. The 11-50 half of each batch will nearly always need a different hook.

**What to use, and why**
- **Run both sources on every firm.** Indeed alone missed 7 of 41 hiring firms and LinkedIn alone missed 17 of 41, and each one finds firms the other misses.
- **Step 1, free check:** Crustdata keeps a copy of Indeed's listings. It counts leasing posts for 120 firm websites in one search, for $0.
- **Step 2, LinkedIn:** Blitz finds leasing posts from the last 30 days using the company LinkedIn page we already store. We only pay when it finds something.
- **Step 3, live Indeed:** crawl4ai searches Indeed directly with 3 versions of the name: our CRM name, the brand name from LinkedIn, and "<name> leasing". This catches what Crustdata misses (3 of 27 in the 120-firm sample). Empty searches are free.
- **Billing:** all three are pay-as-you-go on treg, with no subscription.

**Cost**
- **Per firm:** about $0.0005 per check, plus about $0.001 once to get each firm's LinkedIn ID and name versions.
- **Per 25-account batch:** under $0.05, including that one-time lookup.
- **Per 1,000 firms:** about $1.50 the first time, then about $0.50 for each re-check.
- **Skip Crustdata's paid job details** ($0.009 each). Indeed and LinkedIn already give us the title, city and date.

**Where this goes wrong, and the rule for each**
1. **We match the wrong firm.**
   - A search for "Atrium" pulls in Atrium Health, and there are 13 different "AFI"s on Indeed.
   - Jobs often sit under a legal or property name: Polinger's role shows on Indeed as "Congressional Properties LP".
   - Rule: match LinkedIn jobs by company page, never by name. Match Indeed jobs only on an exact name from each firm's stored list of names.
   - Also check we stored the right LinkedIn page: 1 of the 20 we checked was a different company.
2. **We miss jobs without noticing.**
   - When Indeed blocks a search, the result looks exactly like "no jobs".
   - The same search can also return different results on two runs.
   - Rule: zero results never means "not hiring". Read the warning, retry once, and include one firm we know is hiring in every batch as a check.
3. **The dates are wrong.**
   - Reposting resets Indeed's "posted X days ago".
   - The same role has different dates on Indeed, LinkedIn and the firm's site.
   - "Talent pool" posts never expire, and filled jobs stay up.
   - Rule: use the real published date and take the newest one across sources. Drop always-open posts.
   - Copy says "saw you're hiring a leasing consultant in Katy". It never gives a date or says "still open".
4. **The job titles are wrong.**
   - "Leasing" picks up commercial leasing jobs and misses titles like "Resident Specialist".
   - Rule: keep a short list of residential leasing titles and check titles ourselves.
   - Store a simple yes/no plus the newest date, never job counts. One firm showed 752 LinkedIn jobs of all ages.
5. **The rules keep changing.** Indeed and LinkedIn changed their free-listing rules in 2024, 2025 and twice in 2026. Rule: re-run the 7-firm check every quarter. That takes about 15 minutes and costs under $0.05.

**Process risks**
- **Never pull job data through our own LinkedIn seats** (luka, mahan, filip). That risks getting the seats banned. The vendor tools above keep that risk off our seats.
- **treg's sign-in inside Claude has expired.** All research calls went through the treg command-line tool using the token in gtm-hub/.env. Fix the sign-in before we build this. Keep a cost log for each run, because several agents spend from the same treg balance.

**Research spend**
- **Total: $0.33 of the $1.00 cap.** The 3 research passes spent $0.25 and the 3 fact-check passes spent $0.08.
- **Every call is logged**, under /private/tmp/claude-501/-Users-lukaeric--superset-projects-gtm-hub/a9be9c6c-d97e-4074-8666-2e1b1a160913/scratchpad/ in jobs-desk/, jobs-skeptic/, drawing-board/jobs/, drawing-board/jobs_recheck/, jobsrc/ and skeptic_jobs/.

**Decision for you**
- Do you approve Indeed and LinkedIn together as the H2 source, at under $0.05 per batch on treg pay-as-you-go?
- If yes, the next step is to test it on one batch, which I estimate at about 2 hours.