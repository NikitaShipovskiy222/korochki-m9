-- ============================================================
--  korochki.sql  —  Кинотеатр (вариант 9)
--  База: korochki  |  Charset: utf8mb4
-- ============================================================

CREATE DATABASE IF NOT EXISTS korochki
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE korochki;

-- ------------------------------------------------------------
--  Роли пользователей
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS roles (
  id   TINYINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(20) NOT NULL UNIQUE
) ENGINE=InnoDB;

INSERT INTO roles (name) VALUES ('admin'), ('user');

-- ------------------------------------------------------------
--  Пользователи
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
  id         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  login      VARCHAR(60)  NOT NULL UNIQUE,
  password   VARCHAR(255) NOT NULL,          -- werkzeug pbkdf2-sha256
  email      VARCHAR(120),
  role_id    TINYINT UNSIGNED NOT NULL DEFAULT 2,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (role_id) REFERENCES roles(id)
) ENGINE=InnoDB;

-- Тестовые учётные записи (пароли в открытом виде только для разработки)
-- Admin: KorokNET  |  testuser: qazqaz123
INSERT INTO users (login, password, role_id) VALUES
  ('Admin',    'pbkdf2:sha256:260000$salt$hash_admin',    1),
  ('testuser', 'pbkdf2:sha256:260000$salt$hash_testuser', 2);

-- ------------------------------------------------------------
--  Залы
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS halls (
  id         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name       VARCHAR(80) NOT NULL,
  rows_count TINYINT UNSIGNED NOT NULL DEFAULT 10,
  cols_count TINYINT UNSIGNED NOT NULL DEFAULT 16,
  is_active  TINYINT(1)  NOT NULL DEFAULT 1
) ENGINE=InnoDB;

INSERT INTO halls (name, rows_count, cols_count) VALUES
  ('Зал «Иллюзион»', 10, 16),
  ('Зал «Панорама»',  8, 20),
  ('VIP-зал',         6, 10);

-- ------------------------------------------------------------
--  Фильмы
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS movies (
  id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  title       VARCHAR(200) NOT NULL,
  genre       VARCHAR(80),
  duration    SMALLINT UNSIGNED NOT NULL COMMENT 'минуты',
  rating      DECIMAL(3,1),
  poster_url  VARCHAR(300),
  description TEXT,
  is_active   TINYINT(1)  NOT NULL DEFAULT 1
) ENGINE=InnoDB;

INSERT INTO movies (title, genre, duration, rating, description) VALUES
  ('Дюна: Часть вторая', 'Фантастика', 166, 8.5, 'Продолжение эпической саги о Поле Атрейдесе.'),
  ('Оппенгеймер',        'Драма',      180, 8.9, 'История создателя атомной бомбы.'),
  ('Мигель и дракон',    'Анимация',    95, 7.8, 'Приключения мальчика и его необычного друга.'),
  ('Прошлой ночью в Сохо', 'Триллер',  116, 7.3, 'Молодая дизайнер проваливается в прошлое.');

-- ------------------------------------------------------------
--  Сеансы
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sessions (
  id         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  movie_id   INT UNSIGNED NOT NULL,
  hall_id    INT UNSIGNED NOT NULL,
  start_at   DATETIME     NOT NULL,
  price      DECIMAL(8,2) NOT NULL,
  is_active  TINYINT(1)   NOT NULL DEFAULT 1,
  FOREIGN KEY (movie_id) REFERENCES movies(id),
  FOREIGN KEY (hall_id)  REFERENCES halls(id)
) ENGINE=InnoDB;

-- Индекс варианта 9: INDEX(sessions.start_at, hall_id)
CREATE INDEX idx_sessions_start_hall
  ON sessions (start_at, hall_id);

INSERT INTO sessions (movie_id, hall_id, start_at, price) VALUES
  (1, 1, DATE_ADD(CURDATE(), INTERVAL  10 HOUR), 350.00),
  (1, 2, DATE_ADD(CURDATE(), INTERVAL  14 HOUR), 400.00),
  (2, 1, DATE_ADD(CURDATE(), INTERVAL  12 HOUR), 350.00),
  (2, 3, DATE_ADD(CURDATE(), INTERVAL  18 HOUR), 700.00),
  (3, 2, DATE_ADD(CURDATE(), INTERVAL  16 HOUR), 300.00),
  (4, 1, DATE_ADD(CURDATE(), INTERVAL  20 HOUR), 350.00),
  (1, 1, DATE_ADD(CURDATE(), INTERVAL  34 HOUR), 350.00),
  (2, 2, DATE_ADD(CURDATE(), INTERVAL  36 HOUR), 400.00);

-- ------------------------------------------------------------
--  Статусы заявок
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS application_statuses (
  id   TINYINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(40) NOT NULL UNIQUE
) ENGINE=InnoDB;

INSERT INTO application_statuses (name) VALUES
  ('Ожидает оплаты'), ('Оплачено'), ('Отменено');

-- ------------------------------------------------------------
--  Места (состояние занятости — через таблицу бронирований)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS applications (
  id         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id    INT UNSIGNED     NOT NULL,
  session_id INT UNSIGNED     NOT NULL,
  seat_row   TINYINT UNSIGNED NOT NULL,
  seat_col   TINYINT UNSIGNED NOT NULL,
  status_id  TINYINT UNSIGNED NOT NULL DEFAULT 1,
  created_at DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_seat (session_id, seat_row, seat_col),
  FOREIGN KEY (user_id)   REFERENCES users(id),
  FOREIGN KEY (session_id) REFERENCES sessions(id),
  FOREIGN KEY (status_id) REFERENCES application_statuses(id)
) ENGINE=InnoDB;

-- Индексы под целевые запросы
CREATE INDEX idx_apps_user_created
  ON applications (user_id, created_at DESC);

CREATE INDEX idx_apps_status_created
  ON applications (status_id, created_at DESC);

CREATE INDEX idx_apps_session
  ON applications (session_id, status_id);

-- ============================================================
--  EXPLAIN-план (до индекса — для журнала оптимизаций)
--  EXPLAIN SELECT id, start_at, hall_id FROM sessions
--          WHERE start_at >= NOW() ORDER BY start_at LIMIT 20;
-- ============================================================
