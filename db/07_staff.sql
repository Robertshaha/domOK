-- Дополнение к уже развёрнутой базе: блокировка сотрудников и статистика штата.
-- Предметных таблиц не добавляет. Повторный запуск безопасен.

ALTER TABLE users ADD COLUMN IF NOT EXISTS is_blocked boolean NOT NULL DEFAULT false;
ALTER TABLE users ADD COLUMN IF NOT EXISTS block_reason text;
ALTER TABLE users ADD COLUMN IF NOT EXISTS blocked_at timestamp;
ALTER TABLE users ADD COLUMN IF NOT EXISTS blocked_by integer REFERENCES users (user_id);
ALTER TABLE users ADD COLUMN IF NOT EXISTS unblocked_at timestamp;

COMMENT ON COLUMN users.password_hash IS 'bcrypt через pgcrypto: crypt(пароль, gen_salt(''bf'', 8)). Открытый пароль не хранится.';
COMMENT ON COLUMN users.is_active IS 'Включена ли запись. Регистрация создаёт выключенную, включает администратор.';
COMMENT ON COLUMN users.is_blocked IS 'Блокировка администратором. Заблокированный не входит, даже если is_active = true.';
COMMENT ON COLUMN users.block_reason IS 'Обязательная причина последней блокировки.';
COMMENT ON COLUMN users.blocked_at IS 'Время последней блокировки.';
COMMENT ON COLUMN users.blocked_by IS 'Кто заблокировал.';
COMMENT ON COLUMN users.unblocked_at IS 'Время последней разблокировки.';

CREATE OR REPLACE FUNCTION fn_block_user(p_id integer, p_reason text)
RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_reason text := trim(coalesce(p_reason, ''));
    v_id integer;
BEGIN
    PERFORM fn_require_role(ARRAY['dba']);
    IF p_id = fn_uid() THEN
        RAISE EXCEPTION 'нельзя заблокировать свою учётную запись';
    END IF;
    IF length(v_reason) < 5 THEN
        RAISE EXCEPTION 'укажите причину блокировки не короче 5 символов';
    END IF;
    UPDATE users
       SET is_blocked = true,
           is_active = false,
           block_reason = v_reason,
           blocked_at = now(),
           blocked_by = fn_uid(),
           unblocked_at = NULL
     WHERE user_id = p_id
    RETURNING user_id INTO v_id;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'пользователь не найден';
    END IF;
    RETURN v_id;
END;
$$;

CREATE OR REPLACE FUNCTION fn_unblock_user(p_id integer)
RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
BEGIN
    PERFORM fn_require_role(ARRAY['dba']);
    UPDATE users
       SET is_blocked = false,
           is_active = true,
           unblocked_at = now()
     WHERE user_id = p_id
    RETURNING user_id INTO v_id;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'пользователь не найден';
    END IF;
    RETURN v_id;
END;
$$;

CREATE OR REPLACE VIEW v_staff_stats AS
SELECT
    count(*) AS total,
    count(*) FILTER (WHERE is_active AND NOT is_blocked) AS active_count,
    count(*) FILTER (WHERE is_blocked) AS blocked_count,
    count(*) FILTER (WHERE NOT is_active AND NOT is_blocked) AS pending_count,
    count(*) FILTER (WHERE role = 'dba') AS dba_count,
    count(*) FILTER (WHERE role = 'accountant') AS accountant_count,
    count(*) FILTER (WHERE role = 'operator') AS operator_count,
    count(*) FILTER (WHERE role = 'master') AS master_count,
    count(*) FILTER (WHERE role = 'worker') AS worker_count
FROM users;

CREATE OR REPLACE VIEW v_staff_by_role AS
SELECT
    role,
    count(*) AS total,
    count(*) FILTER (WHERE is_active AND NOT is_blocked) AS active_count,
    count(*) FILTER (WHERE is_blocked) AS blocked_count,
    count(*) FILTER (WHERE NOT is_active AND NOT is_blocked) AS pending_count
FROM users
GROUP BY role;

CREATE OR REPLACE VIEW v_tariff_stats AS
SELECT
    count(*) AS total,
    count(*) FILTER (WHERE valid_from <= CURRENT_DATE AND (valid_to IS NULL OR valid_to >= CURRENT_DATE)) AS active_count,
    count(*) FILTER (WHERE valid_to IS NOT NULL AND valid_to < CURRENT_DATE) AS expired_count,
    count(*) FILTER (WHERE valid_from > CURRENT_DATE) AS future_count
FROM tariffs;

GRANT SELECT ON v_staff_stats, v_staff_by_role, v_tariff_stats TO domok_app, domok_reader;
GRANT EXECUTE ON FUNCTION fn_block_user(integer, text) TO domok_app;
GRANT EXECUTE ON FUNCTION fn_unblock_user(integer) TO domok_app;

INSERT INTO users (login, password_hash, full_name, phone, role, work_type, is_active, is_blocked, block_reason, blocked_at, blocked_by)
SELECT
    'blocked.petrov',
    crypt('Demo2026!', gen_salt('bf', 8)),
    'Петров Иван Сергеевич',
    '79031110008',
    'operator',
    NULL,
    false,
    true,
    'учебная блокировка: нарушение дисциплины',
    now(),
    (SELECT user_id FROM users WHERE login = 'admin.volkov')
WHERE NOT EXISTS (SELECT 1 FROM users WHERE login = 'blocked.petrov');

INSERT INTO user_settings (user_id)
SELECT user_id FROM users u
WHERE u.login = 'blocked.petrov'
  AND NOT EXISTS (SELECT 1 FROM user_settings s WHERE s.user_id = u.user_id);
