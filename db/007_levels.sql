-- NIART: two new privacy levels between public and internal. Order matters (levels are compared with <=):
-- public < cluster < lab < internal < confidential
ALTER TYPE sensitivity ADD VALUE IF NOT EXISTS 'cluster' AFTER 'public';
ALTER TYPE sensitivity ADD VALUE IF NOT EXISTS 'lab' AFTER 'cluster';
