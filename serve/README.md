# limitatio

Evaluates a patient case against compiled Swiss drug reimbursement conditions
and reports whether coverage holds, which clause fails, and which facts the
case has not stated.

This distribution is the serving half. It reads compiled predicates from
Postgres and holds no model and no weights, so nothing here can reach a model
endpoint and no model credential is needed; `LIMITATIO_DB_URL` is required and
is the only credential it carries. The compiler that produces those predicates
is the separate `limitatio-compile` distribution.

Full documentation in the repository: https://github.com/tremgan/limitatio
