BEGIN;
CREATE TABLE IF NOT EXISTS public.politics_radar_snapshot (
  key TEXT PRIMARY KEY CHECK (key = 'current'),
  payload JSONB NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
REVOKE ALL ON TABLE public.politics_radar_snapshot FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON TABLE public.politics_radar_snapshot TO ms_collector;
GRANT SELECT ON TABLE public.politics_radar_snapshot TO ms_dashboard;
COMMIT;
