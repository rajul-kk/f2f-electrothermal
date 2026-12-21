# cert-network gate (10 Dec 2026)

**Question.** Does the own sparse network (`tools/f2fet/network.py`) reproduce f2fet's PACT tile operator R at
fixed k on every dry_v2 stack?

**Bar (owner, decision 33, 10 Dec: "rel diff ≤ 1e-6 (Recommended)").** PASS when every stack's max relative
difference |R_own - R_PACT| / R_PACT is at most 1e-6.

**Order, stated plainly.** The record `record/2026-12-10_parity_v1/parity.json` (`parity.py`, `run_parity.sh`) ran
before this bar existed; the owner accepted it as the gated run when setting the bar.

**Verdict: PASS.** Max relative differences 1.9e-8 (f2f), 7.0e-8 (m3d_f0), 7.0e-8 (m3d_f1.9e-3), from
`parity.json` (`<stack>.max_rel_diff`).
