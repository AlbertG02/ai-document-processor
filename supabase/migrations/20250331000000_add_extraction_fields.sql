ALTER TABLE supplier_profiles
ADD COLUMN IF NOT EXISTS extraction_fields TEXT[] DEFAULT NULL;
