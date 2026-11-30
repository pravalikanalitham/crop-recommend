-- Crop Recommender: MySQL 8 schema (InnoDB, utf8mb4)
-- Applied automatically by server.py on startup; safe to run repeatedly.

CREATE TABLE IF NOT EXISTS soil_types (
  id TINYINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(40) NOT NULL,
  CONSTRAINT uq_soil_types_name UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS seasons (
  id TINYINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(40) NOT NULL,
  CONSTRAINT uq_seasons_name UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS crops (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(80) NOT NULL,
  CONSTRAINT uq_crops_name UNIQUE (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS fields (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(80) NOT NULL,
  location VARCHAR(120) NULL,
  soil_type_id TINYINT UNSIGNED NULL,
  area_acres DECIMAL(8,2) NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_fields_soil FOREIGN KEY (soil_type_id) REFERENCES soil_types(id) ON DELETE SET NULL,
  CONSTRAINT chk_fields_area CHECK (area_acres IS NULL OR area_acres >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS recommendations (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  field_id INT UNSIGNED NULL,
  temperature DOUBLE NOT NULL,
  humidity DOUBLE NOT NULL,
  rainfall DOUBLE NOT NULL,
  ph DOUBLE NOT NULL,
  nitrogen DOUBLE NOT NULL,
  phosphorous DOUBLE NOT NULL,
  potassium DOUBLE NOT NULL,
  carbon DOUBLE NOT NULL,
  soil_type_id TINYINT UNSIGNED NOT NULL,
  season_id TINYINT UNSIGNED NOT NULL,
  secondary_season_id TINYINT UNSIGNED NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_rec_time (created_at),
  CONSTRAINT fk_rec_field FOREIGN KEY (field_id) REFERENCES fields(id) ON DELETE SET NULL,
  CONSTRAINT fk_rec_soil FOREIGN KEY (soil_type_id) REFERENCES soil_types(id),
  CONSTRAINT fk_rec_season FOREIGN KEY (season_id) REFERENCES seasons(id),
  CONSTRAINT fk_rec_season2 FOREIGN KEY (secondary_season_id) REFERENCES seasons(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS recommendation_results (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  recommendation_id BIGINT UNSIGNED NOT NULL,
  rank_no TINYINT UNSIGNED NOT NULL,
  crop_id INT UNSIGNED NOT NULL,
  confidence DECIMAL(6,2) NOT NULL,
  CONSTRAINT uq_result_rank UNIQUE (recommendation_id, rank_no),
  CONSTRAINT fk_result_rec FOREIGN KEY (recommendation_id) REFERENCES recommendations(id) ON DELETE CASCADE,
  CONSTRAINT fk_result_crop FOREIGN KEY (crop_id) REFERENCES crops(id),
  CONSTRAINT chk_result_conf CHECK (confidence >= 0 AND confidence <= 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS soil_records (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  field_id INT UNSIGNED NULL,
  record_date DATE NOT NULL,
  nitrogen DOUBLE NOT NULL,
  phosphorous DOUBLE NOT NULL,
  potassium DOUBLE NOT NULL,
  ph DOUBLE NOT NULL,
  carbon DOUBLE NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_soil_date (record_date),
  CONSTRAINT fk_soil_field FOREIGN KEY (field_id) REFERENCES fields(id) ON DELETE CASCADE,
  CONSTRAINT chk_soil_npk CHECK (nitrogen >= 0 AND phosphorous >= 0 AND potassium >= 0),
  CONSTRAINT chk_soil_ph CHECK (ph >= 0 AND ph <= 14),
  CONSTRAINT chk_soil_carbon CHECK (carbon >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT IGNORE INTO soil_types (name) VALUES ('Acidic Soil'), ('Alkaline Soil'), ('Loamy Soil'), ('Neutral Soil'), ('Peaty Soil');

INSERT IGNORE INTO seasons (name) VALUES ('Kharif'), ('Perennial'), ('Rabi'), ('Year-round'), ('Zaid');
