CREATE TABLE quakeflow.pending (
 occurred varchar(17) PRIMARY KEY REFERENCES quakeflow.events(occurred)
);
CREATE FUNCTION quakeflow.capture() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 IF TG_OP <> 'INSERT' THEN
   RAISE EXCEPTION 'Seismic events are append-only';
 END IF;
 INSERT INTO quakeflow.pending VALUES (NEW.occurred);
 RETURN NEW;
END $$;
CREATE TRIGGER capture AFTER INSERT OR UPDATE OR DELETE ON quakeflow.events
FOR EACH ROW EXECUTE FUNCTION quakeflow.capture();
GRANT USAGE ON SCHEMA quakeflow TO quakeflow_cdc;
GRANT SELECT,INSERT ON quakeflow.events TO quakeflow_cdc;
GRANT SELECT,DELETE ON quakeflow.pending TO quakeflow_cdc;
