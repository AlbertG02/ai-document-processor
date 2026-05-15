-- supplier_profiles: per-user learned supplier format profiles
-- Detection signatures are used to match incoming documents to known suppliers.

CREATE TABLE supplier_profiles (
  id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id             UUID        NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  supplier_name       TEXT        NOT NULL,
  detection_signatures TEXT[]     NOT NULL DEFAULT '{}',
  format_notes        TEXT,
  hts_location        TEXT,
  description_style   TEXT,
  ship_to_field       TEXT,
  sample_document_id  UUID        REFERENCES documents(id) ON DELETE SET NULL,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),

  UNIQUE (user_id, supplier_name)
);

CREATE INDEX idx_supplier_profiles_user_id ON supplier_profiles(user_id);

-- Reuse the existing updated_at trigger function from the initial migration.
CREATE TRIGGER supplier_profiles_updated_at
  BEFORE UPDATE ON supplier_profiles
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Row-Level Security: users can only see and manage their own profiles.
ALTER TABLE supplier_profiles ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users manage own supplier profiles"
  ON supplier_profiles
  FOR ALL
  USING  (auth.uid() = user_id)
  WITH CHECK (auth.uid() = user_id);
