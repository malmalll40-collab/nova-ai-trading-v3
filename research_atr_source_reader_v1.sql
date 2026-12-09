-- Reviewed owner provisioning in neondb only. No password or role creation.
-- Do not execute as part of application startup. Existing roles unchanged.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'neondb' THEN RAISE EXCEPTION 'wrong database'; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='nova_atr_source_reader' AND rolcanlogin AND NOT rolinherit AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls) THEN RAISE EXCEPTION 'restricted source reader required'; END IF;
 IF EXISTS(SELECT 1 FROM pg_auth_members WHERE member=(SELECT oid FROM pg_roles WHERE rolname='nova_atr_source_reader')) THEN RAISE EXCEPTION 'role membership prohibited'; END IF;
END $$;
GRANT USAGE ON SCHEMA nova_energy_pro_archive_read,nova_krx_daily_v1 TO nova_atr_source_reader;
GRANT SELECT ON nova_energy_pro_archive_read.manifest,nova_energy_pro_archive_read.chunk,nova_energy_pro_archive_read.verified_member,nova_krx_daily_v1.daily TO nova_atr_source_reader;
-- Dedicated ATR role only: exact historical market index seed.
GRANT USAGE ON SCHEMA nova_krx_archive_v1 TO nova_atr_source_reader;
GRANT SELECT ON nova_krx_archive_v1.index_seed TO nova_atr_source_reader;
COMMIT;
