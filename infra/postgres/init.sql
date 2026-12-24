-- Runs once, when the local databases are first created.
-- Tables come from migrations; this only prepares what migrations rely on.
-- Layout and reasons: docs/database-v2.md

-- Main database: everything the business depends on.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA control;
CREATE SCHEMA audit;
CREATE SCHEMA billing;
CREATE SCHEMA cache;
CREATE SCHEMA knowledge;
CREATE SCHEMA agents;
CREATE SCHEMA demo;

-- Telemetry has its own database, so a slow report cannot lock teams, keys or money.
CREATE DATABASE tomato_telemetry;
\connect tomato_telemetry

CREATE SCHEMA telemetry;
