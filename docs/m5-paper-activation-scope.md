# M5 Paper Activation Scope

The future minimum review scope requires an explicit instrument allowlist; M5
selects no symbols. Only MARKET and LIMIT orders with DAY time-in-force are in
the proposed boundary. GTC is excluded until carry-forward is complete.

The venue is `INTERNAL_DURABLE_PAPER_VENUE`. External broker paper/sandbox
accounts require a separate integration milestone. An operational,
non-synthetic market-data authority is mandatory. Automated CLOSE_POSITIONS,
LIVE, unapproved instruments, order types, policies, models, accounts, venues,
sessions, or effective windows cannot be added silently.

This scope is a decision contract, not an approval or activation.
