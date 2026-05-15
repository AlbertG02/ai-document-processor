CREATE TABLE batch_sessions (
  id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id          UUID        NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  document_ids     UUID[]      NOT NULL DEFAULT '{}',
  total_documents  INT         NOT NULL DEFAULT 0,
  total_line_items INT         NOT NULL DEFAULT 0,
  warning_count    INT         NOT NULL DEFAULT 0,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_batch_sessions_user_id ON batch_sessions(user_id);

ALTER TABLE batch_sessions ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users see own batch sessions"
  ON batch_sessions
  FOR ALL
  USING  (auth.uid() = user_id)
  WITH CHECK (auth.uid() = user_id);
