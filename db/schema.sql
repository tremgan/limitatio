-- The compiled Spezialitätenliste, modelled after core/src/limitatio_core/schema.py.
--
-- The pydantic contract is the source of truth and this file mirrors it. Each
-- `Literal` becomes an enum, so a value outside the vocabulary cannot be
-- stored. Each `model_validator` becomes a CHECK, so a predicate no patient
-- can satisfy is refused here too. Use `cardinality` for the array checks:
-- `array_length` returns NULL on an empty array and a CHECK passes on NULL.
-- The nine kinds get one table each, so a required field can be NOT NULL --
-- `lab_value` needs an analyte and `age` has none to declare.
--
-- Obligations (819), payment mechanics (377) and cross-references (27, none
-- naming a partner) stay inside `limitatio.payload` until something queries
-- them.

-- Closed value spaces. The project's rule is to make a wrong answer
-- unrepresentable rather than forbidden.
CREATE TYPE pred_kind AS ENUM (
  'diagnosis', 'age', 'severity', 'prior_therapy', 'combination_partner',
  'prescriber_specialty', 'risk_profile', 'dose_ceiling', 'lab_value',
  'all_of', 'any_of');
CREATE TYPE therapy_outcome AS ENUM ('failed', 'intolerant', 'either', 'no_progression');
CREATE TYPE dose_per        AS ENUM ('day', 'week', 'month', 'administration');
CREATE TYPE cmp_op          AS ENUM ('<', '<=', '>', '>=', '==');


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
  -- the exact Limitatio. Evaluation loads this and runs in memory; the tables
  -- below are a queryable projection of it, never a second source of truth.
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
  -- a child table pins its kind against this, and prior_therapy also needs
  -- `negated` visible in a CHECK, which a child cannot read across tables
  UNIQUE (id, kind),
  UNIQUE (id, kind, negated),
  -- groups carry no span and no polarity; leaves always carry both
  CONSTRAINT leaf_has_span     CHECK ((kind IN ('all_of', 'any_of')) = (span IS NULL)),
  CONSTRAINT leaf_has_polarity CHECK ((kind IN ('all_of', 'any_of')) = (negated IS NULL))
);


-- One table per kind. The composite (predicate_id, kind) foreign key pins
-- each child to its declared kind, so a node declared 'age' cannot acquire a
-- row in pred_lab_value and invent a tenth kind.

CREATE TABLE pred_diagnosis (
  predicate_id BIGINT PRIMARY KEY REFERENCES predicate (id) ON DELETE CASCADE,
  kind   pred_kind NOT NULL DEFAULT 'diagnosis' CHECK (kind = 'diagnosis'),
  any_of TEXT[] NOT NULL CHECK (cardinality(any_of) >= 1),
  FOREIGN KEY (predicate_id, kind) REFERENCES predicate (id, kind)
);

CREATE TABLE pred_age (
  predicate_id BIGINT PRIMARY KEY REFERENCES predicate (id) ON DELETE CASCADE,
  kind      pred_kind NOT NULL DEFAULT 'age' CHECK (kind = 'age'),
  min_years NUMERIC CHECK (min_years >= 0),
  max_years NUMERIC CHECK (max_years >= 0),
  -- Age._bounds_hold
  CONSTRAINT age_bounds_hold
    CHECK (min_years IS NULL OR max_years IS NULL OR min_years <= max_years),
  FOREIGN KEY (predicate_id, kind) REFERENCES predicate (id, kind)
);

CREATE TABLE pred_severity (
  predicate_id BIGINT PRIMARY KEY REFERENCES predicate (id) ON DELETE CASCADE,
  kind  pred_kind NOT NULL DEFAULT 'severity' CHECK (kind = 'severity'),
  level TEXT NOT NULL,
  FOREIGN KEY (predicate_id, kind) REFERENCES predicate (id, kind)
);

CREATE TABLE pred_prior_therapy (
  predicate_id BIGINT PRIMARY KEY REFERENCES predicate (id) ON DELETE CASCADE,
  kind      pred_kind NOT NULL DEFAULT 'prior_therapy' CHECK (kind = 'prior_therapy'),
  -- mirrored from the base row and foreign-keyed back, so it cannot disagree
  negated   BOOLEAN NOT NULL,
  any_of    TEXT[] NOT NULL DEFAULT '{}',
  min_count INTEGER CHECK (min_count >= 0),
  max_count INTEGER CHECK (max_count >= 0),
  outcome   therapy_outcome NOT NULL DEFAULT 'either',
  -- PriorTherapy._carries_a_claim, in three parts
  CONSTRAINT therapy_carries_a_claim CHECK (
    cardinality(any_of) >= 1 OR min_count IS NOT NULL OR max_count IS NOT NULL),
  CONSTRAINT therapy_counts_hold CHECK (
    min_count IS NULL OR max_count IS NULL OR min_count <= max_count),
  CONSTRAINT negated_therapy_names_it CHECK (NOT negated OR cardinality(any_of) >= 1),
  FOREIGN KEY (predicate_id, kind, negated) REFERENCES predicate (id, kind, negated)
);

CREATE TABLE pred_combination_partner (
  predicate_id BIGINT PRIMARY KEY REFERENCES predicate (id) ON DELETE CASCADE,
  kind    pred_kind NOT NULL DEFAULT 'combination_partner'
            CHECK (kind = 'combination_partner'),
  partner TEXT NOT NULL,
  FOREIGN KEY (predicate_id, kind) REFERENCES predicate (id, kind)
);

CREATE TABLE pred_prescriber_specialty (
  predicate_id BIGINT PRIMARY KEY REFERENCES predicate (id) ON DELETE CASCADE,
  kind        pred_kind NOT NULL DEFAULT 'prescriber_specialty'
                CHECK (kind = 'prescriber_specialty'),
  any_of      TEXT[] NOT NULL DEFAULT '{}',
  institution TEXT,
  -- PrescriberSpecialty._restricts_something
  CONSTRAINT prescriber_restricts_something
    CHECK (cardinality(any_of) >= 1 OR institution IS NOT NULL),
  FOREIGN KEY (predicate_id, kind) REFERENCES predicate (id, kind)
);

CREATE TABLE pred_risk_profile (
  predicate_id BIGINT PRIMARY KEY REFERENCES predicate (id) ON DELETE CASCADE,
  kind   pred_kind NOT NULL DEFAULT 'risk_profile' CHECK (kind = 'risk_profile'),
  any_of TEXT[] NOT NULL CHECK (cardinality(any_of) >= 1),
  FOREIGN KEY (predicate_id, kind) REFERENCES predicate (id, kind)
);

CREATE TABLE pred_dose_ceiling (
  predicate_id BIGINT PRIMARY KEY REFERENCES predicate (id) ON DELETE CASCADE,
  kind  pred_kind NOT NULL DEFAULT 'dose_ceiling' CHECK (kind = 'dose_ceiling'),
  -- NULL is legal: a ceiling with no milligram figure still bounds a
  -- frequency, and requiring a figure invites a fabricated one
  mg    NUMERIC CHECK (mg > 0),
  per   dose_per NOT NULL DEFAULT 'day',
  per_n INTEGER NOT NULL DEFAULT 1 CHECK (per_n >= 1),
  FOREIGN KEY (predicate_id, kind) REFERENCES predicate (id, kind)
);

CREATE TABLE pred_lab_value (
  predicate_id BIGINT PRIMARY KEY REFERENCES predicate (id) ON DELETE CASCADE,
  kind    pred_kind NOT NULL DEFAULT 'lab_value' CHECK (kind = 'lab_value'),
  analyte TEXT NOT NULL,
  op      cmp_op NOT NULL,
  value   NUMERIC NOT NULL,
  unit    TEXT,
  FOREIGN KEY (predicate_id, kind) REFERENCES predicate (id, kind)
);


CREATE INDEX limitatio_trademark_idx ON limitatio (lower(trademark));
CREATE INDEX limitatio_valid_idx     ON limitatio USING GIST (valid);
CREATE INDEX limitatio_text_hash_idx ON limitatio (text_hash);
CREATE INDEX predicate_limitatio_idx ON predicate (limitatio_id);
CREATE INDEX predicate_kind_idx      ON predicate (kind);


-- Every leaf with its block, so per-kind questions stay one statement rather
-- than a nine-way union written out by hand.
CREATE VIEW predicate_leaf AS
SELECT p.id, p.limitatio_id, p.parent_id, p.ord, p.kind, p.span, p.negated,
       l.trademark, l.indication_code, l.text_hash,
       s.month AS snapshot, r.name AS compiler
  FROM predicate p
  JOIN limitatio l    ON l.id = p.limitatio_id
  JOIN snapshot s     ON s.id = l.snapshot_id
  JOIN compiler_run r ON r.id = l.run_id
 WHERE p.kind NOT IN ('all_of', 'any_of');


-- Supabase exposes the public schema through PostgREST, so a table without RLS
-- is readable by anyone holding the publishable key. These rows are published
-- federal prose and are meant to be read, and the policies state that
-- explicitly. Writes stay server-side.
ALTER TABLE snapshot                  ENABLE ROW LEVEL SECURITY;
ALTER TABLE compiler_run              ENABLE ROW LEVEL SECURITY;
ALTER TABLE limitatio                 ENABLE ROW LEVEL SECURITY;
ALTER TABLE predicate                 ENABLE ROW LEVEL SECURITY;
ALTER TABLE pred_diagnosis            ENABLE ROW LEVEL SECURITY;
ALTER TABLE pred_age                  ENABLE ROW LEVEL SECURITY;
ALTER TABLE pred_severity             ENABLE ROW LEVEL SECURITY;
ALTER TABLE pred_prior_therapy        ENABLE ROW LEVEL SECURITY;
ALTER TABLE pred_combination_partner  ENABLE ROW LEVEL SECURITY;
ALTER TABLE pred_prescriber_specialty ENABLE ROW LEVEL SECURITY;
ALTER TABLE pred_risk_profile         ENABLE ROW LEVEL SECURITY;
ALTER TABLE pred_dose_ceiling         ENABLE ROW LEVEL SECURITY;
ALTER TABLE pred_lab_value            ENABLE ROW LEVEL SECURITY;

CREATE POLICY "public read" ON snapshot                  FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON compiler_run              FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON limitatio                 FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON predicate                 FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON pred_diagnosis            FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON pred_age                  FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON pred_severity             FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON pred_prior_therapy        FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON pred_combination_partner  FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON pred_prescriber_specialty FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON pred_risk_profile         FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON pred_dose_ceiling         FOR SELECT USING (TRUE);
CREATE POLICY "public read" ON pred_lab_value            FOR SELECT USING (TRUE);
