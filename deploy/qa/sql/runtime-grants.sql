\set ON_ERROR_STOP on

DO $grants$
DECLARE
  schema_name text;
BEGIN
  FOREACH schema_name IN ARRAY ARRAY[
    'inventory', 'discovery', 'collector', 'support',
    'ai', 'identity', 'automation', 'audit_reporting'
  ]
  LOOP
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO jaxon_runtime', schema_name);
    EXECUTE format(
      'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA %I TO jaxon_runtime',
      schema_name
    );
    EXECUTE format(
      'GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA %I TO jaxon_runtime',
      schema_name
    );
    EXECUTE format(
      'GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA %I TO jaxon_runtime',
      schema_name
    );
  END LOOP;
END
$grants$;
