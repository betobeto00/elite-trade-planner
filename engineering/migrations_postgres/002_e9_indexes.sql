-- E9: índices para consultas calientes de plan, catálogo y comandante.
CREATE INDEX IF NOT EXISTS idx_bp_eng_blueprint ON blueprint_engineers(blueprint_id, engineer_id);
CREATE INDEX IF NOT EXISTS idx_exp_eng_experimental ON experimental_engineers(experimental_id, engineer_id);
CREATE INDEX IF NOT EXISTS idx_eng_req_engineer ON engineer_requirements(engineer_id);
CREATE INDEX IF NOT EXISTS idx_eng_ref_engineer ON engineer_referrals(engineer_id);
CREATE INDEX IF NOT EXISTS idx_materials_kind_key ON materials(kind, key);
CREATE INDEX IF NOT EXISTS idx_build_modules_blueprint ON build_modules(blueprint_id);
CREATE INDEX IF NOT EXISTS idx_plan_runs_build ON plan_runs(build_id);
CREATE INDEX IF NOT EXISTS idx_snapshot_engineers ON commander_engineers(snapshot_id);
CREATE INDEX IF NOT EXISTS idx_snapshot_loadout ON commander_loadout_modules(snapshot_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_created ON commander_snapshots(id DESC);
