-- The compiled Spezialitätenliste, modelled after core/src/limitatio_core/schema.py.
--
-- `limitatio.payload` is the source of truth and the only thing the serving
-- tier reads. `predicate` projects the entry tree into rows so the corpus can
-- be queried by kind and span; whatever a kind decodes into stays in the
-- payload. Nine per-kind tables mirrored those decoded fields until December
-- 2026 and were removed: nothing queried them, and a second copy of a value
-- nobody reads is a copy free to drift from the one that serves.

-- Closed value spaces. The project's rule is to make a wrong answer
-- unrepresentable rather than forbidden.
CREATE TYPE pred_kind AS ENUM (
  'diagnosis', 'age', 'severity', 'prior_therapy', 'combination_partner',
  'monotherapy', 'prescriber_specialty', 'risk_profile', 'dose_ceiling',
  'lab_value', 'all_of', 'any_of');
-- A kind added here needs `ALTER TYPE pred_kind ADD VALUE` against any database
-- that already exists, outside a transaction, or `load.py` aborts on the first
-- predicate carrying it -- the enum is what the `predicate` projection is keyed
-- on. `monotherapy` was added on 2026-12-18 and the live database was recreated
-- rather than altered, which is why no migration file accompanies it.


-- Which monthly publication a record came from. The federal list is reissued
-- monthly and coverage is judged against the edition in force, so the
-- snapshot is one of the two time axes here.
CREATE TABLE snapshot (
  id         BIGSERIAL PRIMARY KEY,
  month      TEXT NOT NULL UNIQUE,             -- '2026-12'
  pulled_at  TIMESTAMPTZ,
  source_url TEXT,
  n_blocks   INTEGER,
  sha256     TEXT
);

-- Which compiler produced a record, with enough detail to reproduce it. The
-- README's central caveat rests on provenance, and these columns are what let
-- a reported number be checked against the run that produced it.
--
-- The model columns are NULL for `baseline`, which has no model, endpoint or
-- temperature to record -- that is the rules being the rules, not a gap. They
-- are filled for a model run from the predictions file's `meta`, which
-- `db/load.py --run-meta` passes; without it they were NULL for every run,
-- including the ones the claim above is about.
CREATE TABLE compiler_run (
  id            BIGSERIAL PRIMARY KEY,
  name          TEXT NOT NULL UNIQUE,          -- 'baseline' | 'union(baseline + llm:...)'
  model         TEXT,
  endpoint      TEXT,
  backend       TEXT,                          -- 'remote' | 'pydantic_ai'
  temperature   NUMERIC,
  seed          INTEGER,
  max_tokens    INTEGER,
  prompt_sha256 TEXT,
  gold_sha256   TEXT,
  -- Defaulted rather than inserted, because `_run_id` builds its column list
  -- from what the caller supplied and a timestamp nobody passes is a timestamp
  -- nobody has. Refreshed on conflict, so it reads as "when this run last
  -- loaded" rather than when the name was first seen.
  run_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- One rule block: a trademark, an indication, and the prose it was compiled
-- from. Snapshot and run belong to the identity, so two months and two
-- compilers can sit side by side and be compared.
CREATE TABLE limitatio (
  id                     BIGSERIAL PRIMARY KEY,
  snapshot_id            BIGINT NOT NULL REFERENCES snapshot (id),
  run_id                 BIGINT NOT NULL REFERENCES compiler_run (id),
  trademark              TEXT NOT NULL,
  -- NULL in 1037 of 2255 records; coalesced on load so it can sit in a key
  indication_code        TEXT NOT NULL DEFAULT '',
  text_hash              TEXT NOT NULL,
  text                   TEXT NOT NULL,
  valid_from             DATE NOT NULL,
  valid_to               DATE,                 -- NULL in 1639 records: open-ended
  requires_cost_approval BOOLEAN NOT NULL DEFAULT FALSE,
  transmit_code          TEXT,
  -- the exact Limitatio. Evaluation loads this and runs in memory; `predicate`
  -- below is a queryable projection of it, never a second source of truth.
  payload                JSONB NOT NULL,
  valid DATERANGE GENERATED ALWAYS AS (daterange(valid_from, valid_to, '[]')) STORED,
  UNIQUE (snapshot_id, run_id, trademark, indication_code, text_hash)
);


-- A node of the entry tree: one of the nine kinds, or a group. `negated` sits
-- here because schema.py carries it on Predicate as a flag over a single
-- clause.
--
-- `parent_id` keeps the tree intact. Flattening collapses a disjunction into a
-- conjunction, and reading "A or B" as "A and B" makes a block stricter than
-- the German says.
CREATE TABLE predicate (
  id           BIGSERIAL PRIMARY KEY,
  limitatio_id BIGINT NOT NULL REFERENCES limitatio (id) ON DELETE CASCADE,
  parent_id    BIGINT REFERENCES predicate (id) ON DELETE CASCADE,  -- NULL = child of entry
  ord          INTEGER NOT NULL,
  kind         pred_kind NOT NULL,
  span         TEXT,
  negated      BOOLEAN,
  -- groups carry no span and no polarity; leaves always carry both
  CONSTRAINT leaf_has_span     CHECK ((kind IN ('all_of', 'any_of')) = (span IS NULL)),
  CONSTRAINT leaf_has_polarity CHECK ((kind IN ('all_of', 'any_of')) = (negated IS NULL))
);


CREATE INDEX limitatio_trademark_idx ON limitatio (lower(trademark));
CREATE INDEX limitatio_valid_idx     ON limitatio USING GIST (valid);
CREATE INDEX limitatio_text_hash_idx ON limitatio (text_hash);
CREATE INDEX predicate_limitatio_idx ON predicate (limitatio_id);
CREATE INDEX predicate_kind_idx      ON predicate (kind);


-- Supabase exposes the public schema through PostgREST, so a table without RLS
-- is readable by anyone holding the publishable key. These rows are published
-- federal prose and are meant to be read, and the policies state that
-- explicitly. Writes stay server-side.
ALTER TABLE snapshot                  ENABLE ROW LEVEL SECURITY;
ALTER TABLE compiler_run              ENABLE ROW LEVEL SECURITY;
ALTER TABLE limitatio                 ENABLE ROW LEVEL SECURITY;
ALTER TABLE predicate                 ENABLE ROW LEVEL SECURITY;

CREATE POLICY "public read" ON snapshot                  FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON compiler_run              FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON limitatio                 FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON predicate                 FOR SELECT USING (TRUE);
