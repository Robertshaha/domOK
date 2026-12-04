-- Регистрация с экрана входа и аварийная правка администратора.
-- Повторный запуск безопасен.

CREATE OR REPLACE FUNCTION fn_register_account(p_login text, p_password text, p_name text, p_phone text)
RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
    v_login text := lower(trim(coalesce(p_login, '')));
BEGIN
    IF v_login !~ '^[a-z0-9._]{3,50}$' THEN
        RAISE EXCEPTION 'логин: 3–50 символов, латиница, цифры, точка или подчёркивание';
    END IF;
    IF length(coalesce(p_password, '')) < 8 THEN
        RAISE EXCEPTION 'пароль не короче 8 символов';
    END IF;
    IF length(trim(coalesce(p_name, ''))) < 3 THEN
        RAISE EXCEPTION 'укажите ФИО';
    END IF;
    INSERT INTO users (login, password_hash, full_name, phone, role, work_type, is_active)
    VALUES (
        v_login,
        crypt(p_password, gen_salt('bf', 8)),
        trim(p_name),
        NULLIF(trim(coalesce(p_phone, '')), ''),
        'operator',
        NULL,
        false
    )
    RETURNING user_id INTO v_id;
    INSERT INTO user_settings (user_id) VALUES (v_id);
    RETURN v_id;
EXCEPTION
    WHEN unique_violation THEN
        RAISE EXCEPTION 'такой логин уже есть';
END;
$$;

CREATE OR REPLACE FUNCTION fn_dba_adjust_amount(p_entry integer, p_amount numeric, p_protocol text)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
BEGIN
    PERFORM fn_require_role(ARRAY['dba']);
    IF length(trim(coalesce(p_protocol, ''))) < 3 THEN
        RAISE EXCEPTION 'укажите номер протокола';
    END IF;
    IF p_amount IS NULL OR p_amount < 0 THEN
        RAISE EXCEPTION 'сумма не может быть отрицательной';
    END IF;
    PERFORM set_config('app.protocol', trim(p_protocol), true);
    UPDATE entries
       SET amount = round(p_amount, 2)
     WHERE entry_id = p_entry
       AND entry_kind IN ('accrual', 'recalc', 'payment')
    RETURNING entry_id INTO v_id;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'строка начисления или оплаты не найдена';
    END IF;
END;
$$;

GRANT EXECUTE ON FUNCTION fn_register_account(text, text, text, text) TO domok_app;
GRANT EXECUTE ON FUNCTION fn_dba_adjust_amount(integer, numeric, text) TO domok_app;
