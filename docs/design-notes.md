# Design notes

## Decided

- **Audience:** agencies and consultancies serving several D2C brands, where each client's data must stay separate.
- **Isolation by folder.** One folder per client, read independently, never pooled. This is the simplest design that makes confidentiality checkable: a test shows each client's results are the same with or without the others, and another shows a report names only its own client.
- **One client's failure never blocks the rest.** Errors are caught per client and reported with the client's name; the command's exit code still signals that something failed.
- **Slug validation and path resolution** prevent a client name from pointing outside the workspace.
- **Fee viability from the client's economics** (Module 1, Lesson 4 of the course repository), reported as a required lift with editable bands, and with an explicit label when gross margin stands in for contribution margin.
- **Triage thresholds are defaults, not benchmarks,** and are stated in the output.

## Shared code

The unit-economics, reconciliation, validation and rendering code in `src/agency_analytics/core/` is copied from `d2c-analytics` (commit 6d79202). Building this product exposed a bug in that code (months with no cost rows reported a CAC of 0), which was fixed there first and copied here. That is the cost of copying: fixes must be carried across by hand. When a third product needs the same functions, extract a small shared package that all three import. Doing it before then would mean designing an interface from one example.

## Not decided (these belong to the product owner)

- Hosted version: authentication, per-client roles, storage, and how client data is handled under the privacy rules of each market.
- Pricing, licence, and whether any of it is open-source.
- Which platforms to build connectors for.
- Whether the fee check should also model result-linked fees (it currently only sizes the requirement).

## Known gaps

- Never run on real client files.
- No access control beyond the file system.
- The demo's clients all have unprofitable acquisition, so the demo never shows an "OK" status.
- Windows and macOS were not tested.
