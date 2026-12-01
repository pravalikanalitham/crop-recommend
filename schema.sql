CREATE DATABASE IF NOT EXISTS crop_recommender
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE crop_recommender;

CREATE TABLE IF NOT EXISTS fields (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(150) NOT NULL,
  location VARCHAR(255) NULL,
  soil VARCHAR(100) NULL,
  area_acres DOUBLE NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS recommendations (
  id INT AUTO_INCREMENT PRIMARY KEY,
  inputs JSON NOT NULL,
  recommendations JSON NOT NULL,
  field_id INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_recommendations_created_at (created_at),
  INDEX idx_recommendations_field_id (field_id),
  CONSTRAINT fk_recommendations_field
    FOREIGN KEY (field_id) REFERENCES fields(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS soil_records (
  id INT AUTO_INCREMENT PRIMARY KEY,
  `date` DATE NOT NULL,
  Nitrogen DOUBLE NOT NULL,
  Phosphorous DOUBLE NOT NULL,
  Potassium DOUBLE NOT NULL,
  PH DOUBLE NOT NULL,
  Carbon DOUBLE NOT NULL,
  field_id INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_soil_date (`date`),
  INDEX idx_soil_field_id (field_id),
  CONSTRAINT fk_soil_field
    FOREIGN KEY (field_id) REFERENCES fields(id) ON DELETE CASCADE
) ENGINE=InnoDB;
