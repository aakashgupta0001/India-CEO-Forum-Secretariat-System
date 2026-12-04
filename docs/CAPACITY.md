# Capacity and response times (brief section 8)

Measured 4 December 2026 on the host computer (Intel Core Ultra 5 125H, 18 logical processors, 23.5 GB memory) with
made-up data. Requests came from the same computer, so network delay and browser drawing time are not included.

## Test data

200 member companies, 1,000 contacts, 500 meetings with 10,000 attendance rows, 500 workplan items, 3,000 actions,
3,000 correspondence entries, 5,000 document records with searchable text (database 63 MB). No real files were stored.

## One user

| Screen | Time |
|---|---|
| Lists, member page, timeline, calendar | under 0.2 s |
| Dashboard | 0.4 s |
| Search everything | 0.2 to 0.3 s |
| Gallery | 0.4 s |
| Member engagement view | 1.2 s |
| Excel export of 3,000 actions | 2.0 s |

The brief's example target, finding a document by tag or text within 30 seconds, is well within reach at this size.

## Several people opening pages at once (reading only)

| At once | Typical | Slowest |
|---|---|---|
| 1 | 0.07 s | 0.24 s |
| 5 | 0.14 s | 0.50 s |
| 10 | 0.41 s | 0.75 s |

Measured with the sign-in-free server. Network mode (HTTPS) uses a different server and was not measured.

## Proposed stated limits

- Up to **10 people using it at the same time**, mostly reading.
- Record volumes up to the test data above. Beyond that, measure again.
- Storage is the disk: files are the main cost. As a guide, 1,000 phone photographs of 4 MB need about 4 GB, and each
  backup copies everything.
- One file upload up to 4 GB (not tested at that size). Portal uploads up to 200 MB a file.

Not measured: many people saving at once (the database writes one change at a time), large recordings, or years of
backups. Section 15 sizing figures (users, members, media volume) are still unconfirmed.
