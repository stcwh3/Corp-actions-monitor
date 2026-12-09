# Incident log

Newest first. Each entry is written blameless-postmortem style: what happened, how it was
detected, why it happened, what fixed it, and what stops it happening again.

| # | Date | Severity | Summary | Status |
|---|---|---|---|---|
| 1 | 2026-12-09 | Medium | Run reported success but listed no actions because of a date-field mismatch | Resolved |

---

## INC-1: Run reported success but listed no actions

**Date:** 2026-12-09 · **Severity:** Medium (no data lost, but upcoming events were hidden) · **Status:** Resolved

### Summary
The first live run fetched and stored 4 corporate actions, then printed
"No corporate actions found in this window." The data was in the database; the listing hid it.
A monitor that silently shows nothing is worse than one that fails loudly, because "nothing to
report" looks like a normal day.

### Impact
- Four upcoming dividend payments (MSFT, DIA, NVDA, GOOGL, paying between Dec 10 and Dec 23)
  were stored but not shown.
- No positions were affected: none of the four names were held at the time.

### Detection
The run's own summary contradicted its output: `4 actions, 4 new` followed by an empty list.
Comparing what was fetched with what was displayed exposed the gap.

### Root cause
Two different dates were in play:
1. **Alpaca filters by `process_date`.** For cash dividends this is the pay date.
2. **The listing filtered by ex-date only.** All four dividends had ex-dates in November or early
   December, before the window, but pay dates inside it.

So the API correctly returned actions processing in the window, and the listing correctly applied
its own rule; the two rules simply disagreed. The assumption that both sides used the same date was
never checked.

### Investigation
```sql
SELECT action_type, symbol, effective_date, process_date, payable_date FROM corporate_actions;
```
Every row had an `effective_date` (ex-date) before the window start and a `process_date` /
`payable_date` inside it.

### Resolution
1. The listing now includes an action if **either** its ex/effective date **or** its pay date falls
   in the window, and shows both dates. They are separate operational events: on the ex-date the
   price or share count adjusts; on the pay date cash or new shares arrive.
2. The fetch now looks 60 days past the window, so an action that goes ex soon but pays weeks later
   is still retrieved.
3. Added a regression test: an action whose ex-date has passed but whose pay date is in the window
   must be listed.

### Prevention and lessons
- **Verify which field a vendor filters on** before building logic on top of it.
- **Reconcile counts at every stage.** Fetched, stored and displayed should agree, or the
  difference should be explained.
- **Follow-up:** print a warning when actions were fetched but none are displayed.
