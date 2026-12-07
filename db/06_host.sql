-- На внешнем хосте приложение ходит под владельцем базы.
-- Роли учёта всё равно нужны: администратор показывает SET ROLE role_operator.

DO $$
BEGIN
    EXECUTE format(
        'GRANT role_operator, role_master, role_worker, role_accountant, role_dba TO %I',
        session_user
    );
EXCEPTION
    WHEN undefined_object THEN
        NULL;
    WHEN OTHERS THEN
        NULL;
END $$;
