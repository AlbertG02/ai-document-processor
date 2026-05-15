-- Extend supplier_profiles with fields captured by AI format detection
ALTER TABLE supplier_profiles
  ADD COLUMN IF NOT EXISTS description_language     TEXT,
  ADD COLUMN IF NOT EXISTS qty_unit_merged          BOOLEAN,
  ADD COLUMN IF NOT EXISTS weight_per_line          BOOLEAN,
  ADD COLUMN IF NOT EXISTS has_line_numbers         BOOLEAN,
  ADD COLUMN IF NOT EXISTS ship_to_field_name       TEXT,
  ADD COLUMN IF NOT EXISTS hts_format_example       TEXT,
  ADD COLUMN IF NOT EXISTS hts_needs_country_strip  BOOLEAN,
  ADD COLUMN IF NOT EXISTS hts_needs_formatting     BOOLEAN;
