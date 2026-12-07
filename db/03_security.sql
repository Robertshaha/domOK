-- Роли СУБД. Приложение ходит под domok_app и пишет через функции владельца.
-- Прямой INSERT тарифа от роли оператора запрещён: это проверяется на стенде.

DO $$ BEGIN CREATE ROLE role_operator NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE role_master NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE role_worker NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE role_accountant NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE role_dba NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN CREATE ROLE domok_app LOGIN PASSWORD 'domok_app_pwd' NOINHERIT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE domok_reader LOGIN PASSWORD 'domok_reader_pwd' NOINHERIT; EXCEPTION WHEN duplicate_object THEN NULL; END $$;

GRANT role_operator TO domok_app;
GRANT role_master TO domok_app;
GRANT role_worker TO domok_app;
GRANT role_accountant TO domok_app;
GRANT role_dba TO domok_app;

GRANT USAGE ON SCHEMA public TO domok_app, domok_reader,
    role_operator, role_master, role_worker, role_accountant, role_dba;

GRANT SELECT ON ALL TABLES IN SCHEMA public TO
    domok_app, role_operator, role_master, role_worker, role_accountant, role_dba;

GRANT INSERT, UPDATE ON user_settings TO domok_app;

GRANT INSERT, UPDATE, DELETE ON
    buildings, premises, users, user_settings, audit_log
    TO role_dba;

GRANT INSERT, UPDATE ON tariffs, periods TO role_accountant;
GRANT INSERT, UPDATE ON entries TO role_accountant;
GRANT INSERT, UPDATE ON accounts, residents, resident_premises TO role_accountant;
GRANT UPDATE ON requests TO role_master, role_worker;
GRANT INSERT ON requests TO role_operator;

GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO
    domok_app, role_accountant, role_dba, role_operator, role_master;

GRANT SELECT ON v_debt, v_debt_by_building, v_request_stats, v_month_flow,
    v_open_requests, v_current_tariffs
    TO domok_reader;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO domok_app;
GRANT EXECUTE ON ALL PROCEDURES IN SCHEMA public TO domok_app;
GRANT EXECUTE ON FUNCTION fn_register_account(text, text, text, text) TO domok_app;
GRANT EXECUTE ON FUNCTION fn_dba_adjust_amount(integer, numeric, text) TO domok_app;
