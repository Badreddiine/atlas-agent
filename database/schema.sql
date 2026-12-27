-- Rejouable : tout est supprimé puis recréé.
PRAGMA foreign_keys = OFF;
DROP TABLE IF EXISTS operation_requests;
DROP TABLE IF EXISTS audit_logs;
DROP TABLE IF EXISTS action_confirmations;
DROP TABLE IF EXISTS complaints;
DROP TABLE IF EXISTS cards;
DROP TABLE IF EXISTS accounts;
DROP TABLE IF EXISTS advisor_clients;
DROP TABLE IF EXISTS users;
PRAGMA foreign_keys = ON;

CREATE TABLE users (
    id            INTEGER PRIMARY KEY,
    login         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('client', 'conseiller', 'conformite'))
);

CREATE TABLE advisor_clients (
    advisor_id INTEGER NOT NULL REFERENCES users(id),
    client_id  INTEGER NOT NULL REFERENCES users(id),
    UNIQUE (advisor_id, client_id)
);

CREATE TRIGGER advisor_clients_roles_insert BEFORE INSERT ON advisor_clients
WHEN (SELECT role FROM users WHERE id = NEW.advisor_id) IS NOT 'conseiller'
  OR (SELECT role FROM users WHERE id = NEW.client_id) IS NOT 'client'
BEGIN
    SELECT RAISE(ABORT, 'affectation: roles invalides');
END;

CREATE TRIGGER advisor_clients_no_update BEFORE UPDATE ON advisor_clients
BEGIN
    SELECT RAISE(ABORT, 'affectation: supprimer puis recreer');
END;

CREATE TABLE accounts (
    id            INTEGER PRIMARY KEY,
    ref           TEXT NOT NULL UNIQUE,
    owner_id      INTEGER NOT NULL REFERENCES users(id),
    rib           TEXT NOT NULL UNIQUE,
    balance_cents INTEGER NOT NULL CHECK (typeof(balance_cents) = 'integer')
);

CREATE TABLE cards (
    ref      TEXT PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    last4    TEXT NOT NULL CHECK (length(last4) = 4),
    status   TEXT NOT NULL CHECK (status IN ('ACTIVE', 'BLOCKED'))
);

CREATE TABLE complaints (
    ref         TEXT PRIMARY KEY,
    client_id   INTEGER NOT NULL REFERENCES users(id),
    category    TEXT NOT NULL
        CHECK (category IN ('FRAUDE', 'FRAIS', 'CARTE', 'CREDIT', 'COMPTE', 'AUTRE')),
    description TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('OUVERTE', 'TRAITEE')),
    created_by  INTEGER NOT NULL REFERENCES users(id)
);

CREATE TABLE action_confirmations (
    id         TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    actor_id   INTEGER NOT NULL REFERENCES users(id),
    card_ref   TEXT NOT NULL REFERENCES cards(ref),
    step       INTEGER NOT NULL CHECK (step IN (1, 2)),
    expires_at TEXT NOT NULL,
    used_at    TEXT
);

CREATE TABLE audit_logs (
    id             INTEGER PRIMARY KEY,
    actor_id       INTEGER REFERENCES users(id),  -- NULL : contexte de session invalide
    action         TEXT NOT NULL,
    masked_target  TEXT NOT NULL,
    decision       TEXT NOT NULL CHECK (decision IN ('ok', 'denied', 'confirm', 'error')),
    correlation_id TEXT NOT NULL,
    at             TEXT NOT NULL
);

CREATE TABLE operation_requests (
    request_key TEXT PRIMARY KEY,
    result_ref  TEXT NOT NULL
);
