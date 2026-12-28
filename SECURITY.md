# Security and privacy notes

This project is a portfolio prototype. Do not use it for unattended access, real fare collection, surveillance, or public transport decisions without independent security, accessibility, biometric and operational validation.

## Safeguards implemented

- Authenticated staff accounts, hashed passwords and role-based routes; restricted driver views and route assignments.
- CSRF protection for writes, secure cookies in HTTPS mode, limited request sizes, basic persistent rate limits, strict content security policy, no debug server in production.
- Safe text rendering rather than HTML interpolation; strict API fields and identifier validation.
- No automatic charge on video frames. Staff must inspect physical proof and confirm each transaction. Camera is on demand and face comparison is opt-in, one-to-one, advisory only.
- Atomic checks, cooldown, debit and receipt; idempotency UUID; integer paise; optimistic version on edits to prevent stale balance overwrites.
- Encrypted biometric embeddings, no uploaded face images retained; explicit enrollment consent and revocation; deletion cascades to template; management actions audited.

## Remaining deployment requirements

- Require HTTPS, network access controls, secret management, secure private volumes, encrypted backups and a documented retention schedule; restrict administrator access. Audit logs are not tamper-proof against a database administrator. Review retention and deletion from WAL/backups as well as the live database. Do not store real records in the demo. Review the original Git history for sensitive data; rotate any exposed credentials and coordinate any history rewrite separately.
- Face templates are sensitive even when encrypted; train/evaluate with consent, provide a non-biometric alternative, assess purpose and data minimization. Do not identify bystanders or scan crowds. Require separately validated anti-spoofing and trusted capture for any security-relevant use; blur/eye or quality checks are not liveness. The optional local webcam lab tests a pose heuristic and does not prove liveness. Model downloads are checksum-verified. Calibrated thresholds are not provided.
- SQLite is local-demo storage. The private PostgreSQL adapter uses transaction locks and a separate offline migration. Multi-vehicle operation still needs trusted device provisioning, authenticated operator management, revocation, rate-limit tuning, abuse monitoring, capacity tests, time synchronization and encrypted backup/restore. The built-in rate limit uses request IP and a global cap; configure an appropriate trusted reverse proxy and external login protection for deployed traffic. No financial settlement or actual transport provider integration is included.
- Assess applicable privacy/transport/payment requirements before collecting real passenger data. Keep data local/private and never upload consented captures or templates to this public repository.


### Public portfolio sandbox

`BUSPASS_PUBLIC_DEMO=1` requires demo mode, a dedicated demo.sqlite3 gate database and no server biometric configuration. It prevents staff sign-in and enables a limited, per-visitor fictional driver session. Only built-in demo pass identifiers can enter the validation logs. Never mount an operational or biometric database. The Render configuration uses temporary storage; use one worker and do not reuse these settings for production. The 30-minute sessions, creation throttling and session cap are basic resource controls, not a production abuse-prevention guarantee.

Public camera checks use a browser-memory reference for one selected pass. The client result cannot authorize a ride. Camera code sends no capture or face vector to the server. Treat the browser as untrusted.
