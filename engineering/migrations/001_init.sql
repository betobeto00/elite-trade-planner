PRAGMA foreign_keys = ON;

CREATE TABLE meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE catalog_sources (
  source TEXT PRIMARY KEY,
  version TEXT NOT NULL,
  sha256 TEXT,
  imported_at TEXT NOT NULL
);

CREATE TABLE materials (
  key TEXT PRIMARY KEY,
  edengineer_name TEXT,
  display_en TEXT NOT NULL,
  display_es TEXT,
  kind TEXT NOT NULL CHECK (kind IN ('raw','manufactured','encoded')),
  group_name TEXT,
  rarity TEXT,
  origin_notes TEXT
);

CREATE TABLE material_aliases (
  alias_key TEXT PRIMARY KEY,
  material_key TEXT NOT NULL REFERENCES materials(key),
  note TEXT
);

CREATE TABLE engineers (
  id TEXT PRIMARY KEY,
  ed_id INTEGER UNIQUE,
  edengineer_name TEXT UNIQUE,
  journal_name TEXT,
  display_name TEXT NOT NULL,
  needs_review INTEGER NOT NULL DEFAULT 0,
  system TEXT,
  station TEXT,
  region TEXT NOT NULL DEFAULT 'bubble' CHECK (region IN ('bubble','colonia','other')),
  domain TEXT NOT NULL DEFAULT 'ship' CHECK (domain IN ('ship','on_foot')),
  discovered TEXT,
  notes TEXT,
  source_url TEXT,
  verified_at TEXT
);

CREATE TABLE engineer_requirements (
  id INTEGER PRIMARY KEY,
  engineer_id TEXT NOT NULL REFERENCES engineers(id),
  kind TEXT NOT NULL CHECK (kind IN (
    'activity_rank', 'superpower_rank', 'faction_reputation',
    'permit', 'commodity', 'material_item', 'mining_tonnes',
    'markets_visited', 'bounty_bonds', 'distance_ly', 'credits', 'other'
  )),
  target TEXT,
  value TEXT,
  quantity INTEGER,
  unit TEXT,
  item_key TEXT,
  item_name TEXT,
  auto_detectable INTEGER NOT NULL DEFAULT 0,
  mandatory INTEGER NOT NULL DEFAULT 1,
  notes TEXT,
  sort_order INTEGER NOT NULL DEFAULT 0,
  source_url TEXT,
  verified_at TEXT
);

CREATE TABLE engineer_referrals (
  engineer_id TEXT PRIMARY KEY REFERENCES engineers(id),
  referrer_id TEXT NOT NULL REFERENCES engineers(id),
  rank_required INTEGER NOT NULL DEFAULT 3,
  rank_progress_required REAL NOT NULL DEFAULT 33.34,
  notes TEXT
);

CREATE TABLE blueprints (
  id TEXT PRIMARY KEY,
  module_type TEXT NOT NULL,
  name TEXT NOT NULL,
  name_es TEXT,
  domain TEXT NOT NULL DEFAULT 'ship' CHECK (domain IN ('ship','on_foot')),
  max_grade INTEGER NOT NULL CHECK (max_grade BETWEEN 1 AND 5)
);

CREATE TABLE blueprint_grades (
  blueprint_id TEXT NOT NULL REFERENCES blueprints(id),
  grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 5),
  credit_cost INTEGER,
  PRIMARY KEY (blueprint_id, grade)
);

CREATE TABLE blueprint_ingredients (
  blueprint_id TEXT NOT NULL REFERENCES blueprints(id),
  grade INTEGER NOT NULL,
  material_key TEXT NOT NULL REFERENCES materials(key),
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  PRIMARY KEY (blueprint_id, grade, material_key),
  FOREIGN KEY (blueprint_id, grade) REFERENCES blueprint_grades(blueprint_id, grade)
);

CREATE TABLE blueprint_engineers (
  blueprint_id TEXT NOT NULL REFERENCES blueprints(id),
  engineer_id TEXT NOT NULL REFERENCES engineers(id),
  max_grade INTEGER NOT NULL CHECK (max_grade BETWEEN 1 AND 5),
  PRIMARY KEY (blueprint_id, engineer_id)
);

CREATE TABLE experimentals (
  id TEXT PRIMARY KEY,
  module_type TEXT NOT NULL,
  name TEXT NOT NULL,
  name_es TEXT,
  domain TEXT NOT NULL DEFAULT 'ship' CHECK (domain IN ('ship','on_foot'))
);

CREATE TABLE experimental_ingredients (
  experimental_id TEXT NOT NULL REFERENCES experimentals(id),
  material_key TEXT NOT NULL REFERENCES materials(key),
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  PRIMARY KEY (experimental_id, material_key)
);

CREATE TABLE experimental_engineers (
  experimental_id TEXT NOT NULL REFERENCES experimentals(id),
  engineer_id TEXT NOT NULL REFERENCES engineers(id),
  PRIMARY KEY (experimental_id, engineer_id)
);

CREATE TABLE module_mappings (
  item_symbol TEXT PRIMARY KEY,
  module_type TEXT NOT NULL,
  display_en TEXT,
  display_es TEXT,
  default_size INTEGER,
  default_class INTEGER,
  notes TEXT
);

CREATE TABLE blueprint_aliases (
  module_type TEXT NOT NULL,
  alias_key TEXT NOT NULL,
  blueprint_id TEXT NOT NULL REFERENCES blueprints(id),
  source TEXT,
  notes TEXT,
  PRIMARY KEY (module_type, alias_key)
);

CREATE TABLE experimental_aliases (
  module_type TEXT NOT NULL,
  alias_key TEXT NOT NULL,
  experimental_id TEXT NOT NULL REFERENCES experimentals(id),
  source TEXT,
  notes TEXT,
  PRIMARY KEY (module_type, alias_key)
);

CREATE TABLE commander_snapshots (
  id INTEGER PRIMARY KEY,
  captured_at TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('journals','upload','api')),
  journal_dir TEXT,
  materials_at TEXT,
  engineers_at TEXT,
  loadout_at TEXT,
  active_ship_type TEXT,
  active_ship_ident TEXT,
  active_ship_name TEXT
);

CREATE TABLE commander_materials (
  snapshot_id INTEGER NOT NULL REFERENCES commander_snapshots(id) ON DELETE CASCADE,
  material_key TEXT NOT NULL,
  category TEXT NOT NULL CHECK (category IN ('raw','manufactured','encoded')),
  count INTEGER NOT NULL CHECK (count >= 0),
  PRIMARY KEY (snapshot_id, material_key)
);

CREATE TABLE commander_engineers (
  snapshot_id INTEGER NOT NULL REFERENCES commander_snapshots(id) ON DELETE CASCADE,
  ed_id INTEGER NOT NULL,
  engineer_id TEXT,
  engineer_name TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('unlocked','known','invited','acquainted','barred','unknown')),
  rank INTEGER CHECK (rank BETWEEN 0 AND 5),
  rank_progress REAL CHECK (rank_progress BETWEEN 0 AND 100),
  raw_progress TEXT,
  PRIMARY KEY (snapshot_id, ed_id)
);

CREATE TABLE commander_loadout_modules (
  snapshot_id INTEGER NOT NULL REFERENCES commander_snapshots(id) ON DELETE CASCADE,
  slot TEXT NOT NULL,
  item_symbol TEXT NOT NULL,
  module_type TEXT,
  engineering_json TEXT,
  PRIMARY KEY (snapshot_id, slot)
);

CREATE TABLE builds (
  id INTEGER PRIMARY KEY,
  name TEXT,
  ship_type TEXT,
  ship_ident TEXT,
  ship_name TEXT,
  source_format TEXT NOT NULL CHECK (source_format IN ('edsy_url','slef','journal_loadout','normalized')),
  source_ref TEXT,
  raw_import_json TEXT,
  normalized_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE build_modules (
  id INTEGER PRIMARY KEY,
  build_id INTEGER NOT NULL REFERENCES builds(id) ON DELETE CASCADE,
  slot TEXT,
  item_symbol TEXT NOT NULL,
  module_type TEXT,
  display_name TEXT,
  size INTEGER,
  class INTEGER,
  rating TEXT,
  engineered INTEGER NOT NULL DEFAULT 0,
  blueprint_id TEXT REFERENCES blueprints(id),
  blueprint_raw TEXT,
  target_grade INTEGER CHECK (target_grade BETWEEN 1 AND 5),
  experimental_id TEXT REFERENCES experimentals(id),
  experimental_raw TEXT,
  declared_engineer_id TEXT REFERENCES engineers(id),
  raw_engineering_json TEXT,
  unmatched_reason TEXT
);

CREATE TABLE plan_runs (
  id INTEGER PRIMARY KEY,
  build_id INTEGER NOT NULL REFERENCES builds(id) ON DELETE CASCADE,
  snapshot_id INTEGER REFERENCES commander_snapshots(id) ON DELETE SET NULL,
  options_json TEXT NOT NULL,
  assumptions_json TEXT NOT NULL,
  result_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE settings (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL
);

CREATE INDEX idx_bp_grades_blueprint ON blueprint_grades(blueprint_id);
CREATE INDEX idx_bp_ing_blueprint ON blueprint_ingredients(blueprint_id, grade);
CREATE INDEX idx_bp_eng_engineer ON blueprint_engineers(engineer_id);
CREATE INDEX idx_exp_eng_engineer ON experimental_engineers(engineer_id);
CREATE INDEX idx_build_modules_build ON build_modules(build_id);
CREATE INDEX idx_snapshot_materials ON commander_materials(snapshot_id);

INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', '1');
