-- One-time setup for the dashboard's read-only login.
-- Run by hand in Neon's SQL Editor (database: peacock_project).
-- Create the role with SQL, NOT in Neon's Roles page: roles created there
-- are automatically made neon_superuser members (full admin rights).
-- create role dashboard_reader with login password '...';
-- Lives in setup/, not sql/: everything in sql/ runs automatically on every snapshot.
--
-- The dashboard only ever needs to read the marts tables, so that's all
-- this role can do: no raw tables, no writes, no schema changes. If the
-- dashboard's credentials ever leaked, nothing could be changed or deleted.

grant usage on schema marts to dashboard_reader;
grant select on all tables in schema marts to dashboard_reader;

-- dbt rebuilds the marts tables every day; the grants config in
-- dbt_project.yml re-applies SELECT to each rebuilt table.
