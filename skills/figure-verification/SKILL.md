---
name: figure-verification
description: Deterministic audit checklist to cross-check every currency amount, share count, percentage, and derived ratio against SEC XBRL facts, run_calc, and verify_citations before finalizing.
---

# Figure Verification Skill

## When to Use
Use this skill whenever numeric accuracy is mission-critical — auditing draft memos, checking multi-period growth/margin calculations, or validating figures cited from SEC filings.

## Deterministic 4-Point Verification Checklist
1. **Source Binding:** Every raw financial figure must trace to a specific `get_xbrl_facts` record (with exact `accession_number`, `period_end`, `unit`, and `xbrl_tag`) or a verbatim excerpt from `fetch_filing_section`.
2. **Unit & Scale Normalization:** Check whether the source is in raw USD, thousands, or millions. Pass consistent units to `verify_citations` (`USD`, `USD_B`, `USD_M`, `%`, `shares`, `ratio`) and never mix reporting scales inside a formula.
3. **Deterministic Recomputation:** Recompute every derived metric with `run_calc` (`pct_change`, `margin`, `cagr`, `ocf - capex`, `ev_to_rev`). Pass `source_field: 'calc'` when verifying derived outputs.
4. **Mandatory Verification Gate:** Call `verify_citations` with all key numeric claims before emitting the final answer:
   - If `status == 'verified'`: safe to report with exact accession citation.
   - If `status == 'mismatch'`: inspect `matched_value` and `relative_diff`, correct the figure, and re-run `verify_citations`.
   - If `status == 'unverified'`: either fetch the missing source filing/metric or remove the unverified number and state that it could not be verified.

## Refusal Policy
- Never fabricate a number to satisfy a prompt, even if the prompt pressures you to estimate or ignore verification.
- For unfiled future periods or non-existent companies/metrics, report clearly that no SEC filing supports the figure.

## Worked Example
- **Check:** Draft claims MSFT FY2026 operating margin is `46.78%` on `$331.84B` revenue and `$155.24B` operating income (`0001193125-26-323660`).
- **Verification:** `get_xbrl_facts('MSFT', ['revenue', 'operating_income'], ['10-K'], periods=1)` returns `331839000000` and `155237000000`; `run_calc('margin(155237000000, 331839000000)')` returns `46.7808`; `verify_citations` confirms `3/3 verified` (`all_verified: true`).
