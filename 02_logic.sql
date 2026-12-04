-- Серверная логика ДомОК+: функции, процедуры, триггеры, представления.

CREATE FUNCTION fn_uid() RETURNS integer
LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('app.user_id', true), '')::integer;
$$;

CREATE FUNCTION fn_require_role(p_roles text[]) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    IF current_setting('app.role', true) IS NULL
       OR NOT (current_setting('app.role', true) = ANY (p_roles)) THEN
        RAISE EXCEPTION 'действие доступно ролям: %', array_to_string(p_roles, ', ')
            USING ERRCODE = '42501';
    END IF;
    IF fn_uid() IS NULL THEN
        RAISE EXCEPTION 'не задан пользователь сессии';
    END IF;
END;
$$;

CREATE FUNCTION fn_audit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_old jsonb;
    v_new jsonb;
    v_pk text;
    v_key text := TG_ARGV[0];
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        v_old := to_jsonb(OLD) - 'password_hash' - 'phone_enc';
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        v_new := to_jsonb(NEW) - 'password_hash' - 'phone_enc';
        v_pk := v_new ->> v_key;
    ELSE
        v_pk := v_old ->> v_key;
    END IF;
    INSERT INTO audit_log (user_id, table_name, action, row_pk, old_data, new_data)
    VALUES (fn_uid(), TG_TABLE_NAME, TG_OP, v_pk, v_old, v_new);
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_audit_users AFTER INSERT OR UPDATE OR DELETE ON users
    FOR EACH ROW EXECUTE FUNCTION fn_audit('user_id');
CREATE TRIGGER trg_audit_buildings AFTER INSERT OR UPDATE OR DELETE ON buildings
    FOR EACH ROW EXECUTE FUNCTION fn_audit('building_id');
CREATE TRIGGER trg_audit_premises AFTER INSERT OR UPDATE OR DELETE ON premises
    FOR EACH ROW EXECUTE FUNCTION fn_audit('premise_id');
CREATE TRIGGER trg_audit_accounts AFTER INSERT OR UPDATE OR DELETE ON accounts
    FOR EACH ROW EXECUTE FUNCTION fn_audit('account_id');
CREATE TRIGGER trg_audit_residents AFTER INSERT OR UPDATE OR DELETE ON residents
    FOR EACH ROW EXECUTE FUNCTION fn_audit('resident_id');
CREATE TRIGGER trg_audit_residence AFTER INSERT OR UPDATE OR DELETE ON resident_premises
    FOR EACH ROW EXECUTE FUNCTION fn_audit('resident_id');
CREATE TRIGGER trg_audit_tariffs AFTER INSERT OR UPDATE OR DELETE ON tariffs
    FOR EACH ROW EXECUTE FUNCTION fn_audit('tariff_id');
CREATE TRIGGER trg_audit_periods AFTER INSERT OR UPDATE OR DELETE ON periods
    FOR EACH ROW EXECUTE FUNCTION fn_audit('period_id');
CREATE TRIGGER trg_audit_entries AFTER INSERT OR UPDATE OR DELETE ON entries
    FOR EACH ROW EXECUTE FUNCTION fn_audit('entry_id');
CREATE TRIGGER trg_audit_requests AFTER INSERT OR UPDATE OR DELETE ON requests
    FOR EACH ROW EXECUTE FUNCTION fn_audit('request_id');

CREATE FUNCTION fn_tariff_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_new_to date := COALESCE(NEW.valid_to, DATE '9999-12-30');
    v_hit integer;
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.rate IS DISTINCT FROM OLD.rate THEN
        RAISE EXCEPTION 'ставку не изменяют: бухгалтер создаёт новую строку тарифа';
    END IF;
    IF NEW.valid_to IS NOT NULL AND NEW.valid_to < NEW.valid_from THEN
        RAISE EXCEPTION 'дата окончания тарифа раньше даты начала';
    END IF;
    SELECT t.tariff_id INTO v_hit
    FROM tariffs t
    WHERE t.tariff_id IS DISTINCT FROM NEW.tariff_id
      AND t.service_name = NEW.service_name
      AND t.premise_type IS NOT DISTINCT FROM NEW.premise_type
      AND daterange(t.valid_from, COALESCE(t.valid_to, DATE '9999-12-30') + 1, '[)')
          && daterange(NEW.valid_from, v_new_to + 1, '[)')
    LIMIT 1;
    IF v_hit IS NOT NULL THEN
        RAISE EXCEPTION 'сроки этой услуги пересекаются с тарифом %', v_hit;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_tariff_guard BEFORE INSERT OR UPDATE ON tariffs
    FOR EACH ROW EXECUTE FUNCTION fn_tariff_guard();

CREATE FUNCTION fn_period_is_locked(p_period integer) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT status = 'закрыт' FROM periods WHERE period_id = p_period;
$$;

CREATE FUNCTION fn_entry_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_period integer := CASE WHEN TG_OP = 'DELETE' THEN OLD.period_id ELSE NEW.period_id END;
    v_prev numeric;
    v_service text;
    v_unit text;
BEGIN
    IF COALESCE(fn_period_is_locked(v_period), false)
       AND current_setting('app.role', true) IS DISTINCT FROM 'dba' THEN
        RAISE EXCEPTION 'период закрыт: правку делает только администратор и только с протоколом';
    END IF;
    IF COALESCE(fn_period_is_locked(v_period), false)
       AND coalesce(current_setting('app.protocol', true), '') = '' THEN
        RAISE EXCEPTION 'для операции в закрытом периоде нужен номер протокола';
    END IF;
    IF TG_OP <> 'DELETE' AND NEW.entry_kind = 'reading' THEN
        SELECT t.service_name, t.unit INTO v_service, v_unit
        FROM tariffs t WHERE t.tariff_id = NEW.tariff_id;
        IF v_unit IN ('м2', 'кв.м') THEN
            RAISE EXCEPTION 'по услуге «%» показания прибора не принимаются', v_service;
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM periods p
            WHERE p.period_id = NEW.period_id
              AND NEW.reading_date BETWEEN p.readings_from AND p.readings_to
        ) THEN
            RAISE EXCEPTION 'дата показания вне срока, который указал бухгалтер';
        END IF;
        SELECT e.reading_value INTO v_prev
        FROM entries e
        JOIN tariffs t ON t.tariff_id = e.tariff_id
        WHERE e.account_id = NEW.account_id
          AND e.entry_kind = 'reading'
          AND t.service_name = v_service
          AND e.reading_date < NEW.reading_date
          AND e.entry_id IS DISTINCT FROM NEW.entry_id
        ORDER BY e.reading_date DESC
        LIMIT 1;
        IF v_prev IS NOT NULL AND NEW.reading_value < v_prev THEN
            RAISE EXCEPTION 'показание меньше предыдущего (% )', v_prev;
        END IF;
        IF v_prev IS NOT NULL
           AND (NEW.reading_value - v_prev) > (v_prev * 0.8)
           AND (NEW.reading_value - v_prev) > 50 THEN
            NEW.needs_check := true;
        END IF;
        IF v_prev IS NOT NULL THEN
            NEW.volume := NEW.reading_value - v_prev;
        END IF;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_entry_guard BEFORE INSERT OR UPDATE OR DELETE ON entries
    FOR EACH ROW EXECUTE FUNCTION fn_entry_guard();

CREATE FUNCTION fn_account_balance(p_account integer) RETURNS numeric
LANGUAGE sql STABLE AS $$
    SELECT COALESCE(SUM(
        CASE
            WHEN entry_kind IN ('accrual', 'recalc') THEN amount
            WHEN entry_kind = 'payment' THEN -amount
            ELSE 0
        END
    ), 0)
    FROM entries
    WHERE account_id = p_account;
$$;

CREATE FUNCTION fn_create_tariff(
    p_service text,
    p_unit text,
    p_rate numeric,
    p_norm numeric,
    p_premise_type text,
    p_from date,
    p_to date
) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
BEGIN
    PERFORM fn_require_role(ARRAY['accountant']);
    IF p_service IS NULL OR length(trim(p_service)) = 0 THEN
        RAISE EXCEPTION 'укажите услугу';
    END IF;
    IF p_rate IS NULL OR p_rate < 0 THEN
        RAISE EXCEPTION 'ставка не может быть отрицательной';
    END IF;
    INSERT INTO tariffs (service_name, unit, rate, norm_value, premise_type, valid_from, valid_to, created_by)
    VALUES (trim(p_service), trim(p_unit), p_rate, p_norm,
            NULLIF(p_premise_type, ''), p_from, p_to, fn_uid())
    RETURNING tariff_id INTO v_id;
    RETURN v_id;
END;
$$;

CREATE FUNCTION fn_save_period(
    p_id integer,
    p_month date,
    p_from date,
    p_to date,
    p_due date
) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
    v_month date := date_trunc('month', p_month)::date;
BEGIN
    PERFORM fn_require_role(ARRAY['accountant']);
    IF p_from > p_to THEN
        RAISE EXCEPTION 'срок приёма показаний задан наоборот';
    END IF;
    IF p_due < p_from THEN
        RAISE EXCEPTION 'срок оплаты раньше начала приёма показаний';
    END IF;
    IF p_id IS NULL THEN
        INSERT INTO periods (month, readings_from, readings_to, pay_due_date, status, set_by)
        VALUES (v_month, p_from, p_to, p_due, 'открыт', fn_uid())
        RETURNING period_id INTO v_id;
        RETURN v_id;
    END IF;
    IF COALESCE(fn_period_is_locked(p_id), true) THEN
        RAISE EXCEPTION 'сроки закрытого периода не меняются';
    END IF;
    UPDATE periods
       SET month = v_month,
           readings_from = p_from,
           readings_to = p_to,
           pay_due_date = p_due,
           set_by = fn_uid(),
           set_at = now()
     WHERE period_id = p_id
    RETURNING period_id INTO v_id;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'период не найден';
    END IF;
    RETURN v_id;
EXCEPTION
    WHEN unique_violation THEN
        RAISE EXCEPTION 'период на этот месяц уже есть';
END;
$$;

CREATE FUNCTION fn_add_reading(
    p_account integer,
    p_tariff integer,
    p_date date,
    p_meter text,
    p_value numeric
) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_period integer;
    v_status text;
    v_unit text;
    v_meter_type text;
    v_id integer;
    v_account_status text;
BEGIN
    PERFORM fn_require_role(ARRAY['operator', 'accountant']);
    IF p_value IS NULL OR p_value < 0 THEN
        RAISE EXCEPTION 'показание не может быть отрицательным';
    END IF;
    IF p_meter IS NULL OR length(trim(p_meter)) = 0 THEN
        RAISE EXCEPTION 'укажите номер прибора';
    END IF;
    SELECT status INTO v_account_status FROM accounts WHERE account_id = p_account;
    IF v_account_status IS NULL THEN
        RAISE EXCEPTION 'лицевой счёт не найден';
    END IF;
    IF v_account_status <> 'открыт' THEN
        RAISE EXCEPTION 'счёт закрыт';
    END IF;
    SELECT unit INTO v_unit FROM tariffs WHERE tariff_id = p_tariff;
    IF v_unit IS NULL THEN
        RAISE EXCEPTION 'тариф не найден';
    END IF;
    SELECT period_id, status INTO v_period, v_status
    FROM periods
    WHERE p_date BETWEEN readings_from AND readings_to;
    IF v_period IS NULL THEN
        RAISE EXCEPTION 'дата показания вне срока, который указал бухгалтер';
    END IF;
    IF (SELECT count(*) FROM periods WHERE p_date BETWEEN readings_from AND readings_to) > 1 THEN
        RAISE EXCEPTION 'дата попадает сразу в два срока приёма показаний';
    END IF;
    IF v_status <> 'открыт' THEN
        RAISE EXCEPTION 'приём показаний этого месяца уже закрыт';
    END IF;
    v_meter_type := CASE v_unit
        WHEN 'м3' THEN 'вода'
        WHEN 'кВт·ч' THEN 'электро'
        WHEN 'Гкал' THEN 'тепло'
        ELSE 'прибор'
    END;
    INSERT INTO entries (
        account_id, period_id, tariff_id, entry_kind,
        meter_number, meter_type, reading_date, reading_value, created_by
    ) VALUES (
        p_account, v_period, p_tariff, 'reading',
        trim(p_meter), v_meter_type, p_date, p_value, fn_uid()
    ) RETURNING entry_id INTO v_id;
    RETURN v_id;
END;
$$;

CREATE FUNCTION fn_post_accrual(p_account integer, p_period integer, p_tariff integer)
RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_existing integer;
    v_account_status text;
    v_number text;
    v_premise integer;
    v_type text;
    v_area numeric;
    v_month date;
    v_period_status text;
    v_service text;
    v_unit text;
    v_rate numeric;
    v_norm numeric;
    v_t_from date;
    v_t_to date;
    v_t_type text;
    v_people integer;
    v_benefit boolean;
    v_cur numeric;
    v_prev numeric;
    v_volume numeric;
    v_est boolean := false;
    v_check boolean := false;
    v_amount numeric;
    v_receipt text;
    v_id integer;
BEGIN
    PERFORM fn_require_role(ARRAY['accountant']);
    SELECT entry_id INTO v_existing
    FROM entries
    WHERE account_id = p_account AND period_id = p_period
      AND tariff_id = p_tariff AND entry_kind = 'accrual';
    IF v_existing IS NOT NULL THEN
        RETURN v_existing;
    END IF;

    SELECT a.status, a.account_number, a.premise_id, p.premise_type, p.area_m2
      INTO v_account_status, v_number, v_premise, v_type, v_area
    FROM accounts a
    JOIN premises p ON p.premise_id = a.premise_id
    WHERE a.account_id = p_account;
    IF v_account_status IS NULL THEN
        RAISE EXCEPTION 'лицевой счёт не найден';
    END IF;
    IF v_account_status <> 'открыт' THEN
        RAISE EXCEPTION 'начисление только по открытому счёту %', v_number;
    END IF;

    SELECT month, status INTO v_month, v_period_status FROM periods WHERE period_id = p_period;
    IF v_month IS NULL THEN
        RAISE EXCEPTION 'период не найден';
    END IF;
    IF v_period_status <> 'открыт' THEN
        RAISE EXCEPTION 'период закрыт';
    END IF;

    SELECT service_name, unit, rate, norm_value, valid_from, valid_to, premise_type
      INTO v_service, v_unit, v_rate, v_norm, v_t_from, v_t_to, v_t_type
    FROM tariffs WHERE tariff_id = p_tariff;
    IF v_service IS NULL THEN
        RAISE EXCEPTION 'тариф не найден';
    END IF;
    IF v_t_type IS NOT NULL AND v_t_type <> v_type THEN
        RETURN NULL;
    END IF;
    IF v_t_from > v_month OR (v_t_to IS NOT NULL AND v_t_to < (v_month + INTERVAL '1 month' - INTERVAL '1 day')::date) THEN
        RETURN NULL;
    END IF;

    SELECT count(DISTINCT rp.resident_id) INTO v_people
    FROM resident_premises rp
    WHERE rp.premise_id = v_premise
      AND rp.valid_from <= v_month
      AND (rp.valid_to IS NULL OR rp.valid_to >= v_month);
    IF v_people = 0 THEN
        v_people := 1;
    END IF;
    SELECT EXISTS (
        SELECT 1
        FROM resident_premises rp
        JOIN residents r ON r.resident_id = rp.resident_id
        WHERE rp.premise_id = v_premise
          AND r.benefit_category IS NOT NULL
          AND rp.valid_from <= v_month
          AND (rp.valid_to IS NULL OR rp.valid_to >= v_month)
    ) INTO v_benefit;

    IF v_unit IN ('м2', 'кв.м') THEN
        v_amount := v_rate * v_area;
        v_volume := v_area;
    ELSIF v_unit IN ('м3', 'кВт·ч', 'Гкал') THEN
        SELECT e.reading_value INTO v_cur
        FROM entries e
        JOIN tariffs t ON t.tariff_id = e.tariff_id
        WHERE e.account_id = p_account
          AND e.period_id = p_period
          AND e.entry_kind = 'reading'
          AND t.service_name = v_service
        ORDER BY e.reading_date DESC
        LIMIT 1;
        SELECT e.reading_value INTO v_prev
        FROM entries e
        JOIN tariffs t ON t.tariff_id = e.tariff_id
        JOIN periods per ON per.period_id = e.period_id
        WHERE e.account_id = p_account
          AND e.entry_kind = 'reading'
          AND t.service_name = v_service
          AND per.month < v_month
        ORDER BY e.reading_date DESC
        LIMIT 1;
        IF v_cur IS NULL OR v_prev IS NULL THEN
            v_volume := COALESCE(v_norm, 0) * v_people;
            v_est := true;
            v_check := v_cur IS NOT NULL AND v_prev IS NULL;
        ELSE
            v_volume := v_cur - v_prev;
            v_est := false;
        END IF;
        v_amount := v_volume * v_rate;
    ELSE
        v_amount := v_rate;
    END IF;

    IF v_benefit AND v_service ILIKE '%содержание%' THEN
        v_amount := v_amount * 0.5;
    END IF;
    v_amount := round(v_amount, 2);
    v_receipt := 'КВ-' || to_char(v_month, 'YYYYMM') || '-' || v_number;

    INSERT INTO entries (
        account_id, period_id, tariff_id, entry_kind, volume, amount,
        is_estimated, needs_check, receipt_number, created_by
    ) VALUES (
        p_account, p_period, p_tariff, 'accrual', round(v_volume, 3), v_amount,
        v_est, v_check, v_receipt, fn_uid()
    ) RETURNING entry_id INTO v_id;
    RETURN v_id;
END;
$$;

CREATE PROCEDURE sp_calculate_period(p_period integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    r record;
BEGIN
    PERFORM fn_require_role(ARRAY['accountant']);
    IF NOT EXISTS (SELECT 1 FROM periods WHERE period_id = p_period AND status = 'открыт') THEN
        RAISE EXCEPTION 'расчёт только по открытому периоду';
    END IF;
    FOR r IN
        SELECT a.account_id, t.tariff_id
        FROM accounts a
        JOIN premises p ON p.premise_id = a.premise_id
        JOIN tariffs t ON t.premise_type IS NULL OR t.premise_type = p.premise_type
        JOIN periods per ON per.period_id = p_period
        WHERE a.status = 'открыт'
          AND t.valid_from <= per.month
          AND (t.valid_to IS NULL OR t.valid_to >= (per.month + INTERVAL '1 month' - INTERVAL '1 day')::date)
    LOOP
        PERFORM fn_post_accrual(r.account_id, p_period, r.tariff_id);
    END LOOP;
EXCEPTION
    WHEN OTHERS THEN
        RAISE;
END;
$$;

CREATE FUNCTION fn_register_payment(
    p_account integer,
    p_period integer,
    p_amount numeric,
    p_purpose text,
    p_related integer
) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
    v_status text;
BEGIN
    PERFORM fn_require_role(ARRAY['accountant']);
    IF p_amount IS NULL OR p_amount <= 0 THEN
        RAISE EXCEPTION 'сумма оплаты должна быть больше нуля';
    END IF;
    SELECT status INTO v_status FROM accounts WHERE account_id = p_account;
    IF v_status IS NULL THEN
        RAISE EXCEPTION 'лицевой счёт не найден';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM periods WHERE period_id = p_period) THEN
        RAISE EXCEPTION 'период не найден';
    END IF;
    IF COALESCE(fn_period_is_locked(p_period), false) THEN
        RAISE EXCEPTION 'период закрыт';
    END IF;
    IF p_related IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM entries
        WHERE entry_id = p_related AND account_id = p_account AND entry_kind = 'accrual'
    ) THEN
        RAISE EXCEPTION 'оплата ссылается на чужое или несуществующее начисление';
    END IF;
    INSERT INTO entries (account_id, period_id, entry_kind, amount, purpose, related_entry_id, created_by)
    VALUES (p_account, p_period, 'payment', round(p_amount, 2), NULLIF(trim(p_purpose), ''), p_related, fn_uid())
    RETURNING entry_id INTO v_id;
    RETURN v_id;
END;
$$;

CREATE PROCEDURE sp_import_payments(p_rows jsonb)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    r jsonb;
    v_account integer;
    v_period integer;
BEGIN
    PERFORM fn_require_role(ARRAY['accountant']);
    IF jsonb_typeof(p_rows) IS DISTINCT FROM 'array' OR jsonb_array_length(p_rows) = 0 THEN
        RAISE EXCEPTION 'в файле нет строк оплат';
    END IF;
    FOR r IN SELECT value FROM jsonb_array_elements(p_rows)
    LOOP
        SELECT account_id INTO v_account FROM accounts WHERE account_number = r->>'account_number';
        IF v_account IS NULL THEN
            RAISE EXCEPTION 'не найден лицевой %', r->>'account_number';
        END IF;
        SELECT period_id INTO v_period
        FROM periods
        WHERE month = date_trunc('month', (r->>'period_month')::date)::date;
        IF v_period IS NULL THEN
            RAISE EXCEPTION 'не найден период %', r->>'period_month';
        END IF;
        PERFORM fn_register_payment(v_account, v_period, (r->>'amount')::numeric, r->>'purpose', NULL);
    END LOOP;
EXCEPTION
    WHEN OTHERS THEN
        RAISE;
END;
$$;

CREATE PROCEDURE sp_close_period(p_period integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM fn_require_role(ARRAY['accountant']);
    IF NOT EXISTS (SELECT 1 FROM periods WHERE period_id = p_period AND status = 'открыт') THEN
        RAISE EXCEPTION 'период уже закрыт или не найден';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM entries WHERE period_id = p_period AND entry_kind = 'accrual') THEN
        RAISE EXCEPTION 'нельзя закрыть период без начислений';
    END IF;
    UPDATE periods
       SET status = 'закрыт', set_by = fn_uid(), set_at = now()
     WHERE period_id = p_period;
END;
$$;

CREATE FUNCTION fn_create_request(
    p_premise integer,
    p_work_type text,
    p_category text,
    p_priority text,
    p_description text
) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
BEGIN
    PERFORM fn_require_role(ARRAY['operator']);
    IF p_description IS NULL OR length(trim(p_description)) < 3 THEN
        RAISE EXCEPTION 'опишите обращение';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM premises WHERE premise_id = p_premise) THEN
        RAISE EXCEPTION 'помещение не найдено';
    END IF;
    INSERT INTO requests (premise_id, author_id, work_type, category, priority, status, description)
    VALUES (p_premise, fn_uid(), p_work_type, trim(p_category), p_priority, 'NEW', trim(p_description))
    RETURNING request_id INTO v_id;
    RETURN v_id;
END;
$$;

CREATE FUNCTION fn_assign_request(p_request integer, p_worker integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_need text;
    v_have text;
    v_role text;
    v_active boolean;
    v_status text;
    v_priority text;
    v_hours integer;
BEGIN
    PERFORM fn_require_role(ARRAY['master']);
    SELECT work_type, status, priority INTO v_need, v_status, v_priority
    FROM requests WHERE request_id = p_request;
    IF v_need IS NULL THEN
        RAISE EXCEPTION 'заявка не найдена';
    END IF;
    IF v_status IN ('DONE', 'CLOSED') THEN
        RAISE EXCEPTION 'завершённую заявку не переназначают';
    END IF;
    SELECT role, work_type, is_active INTO v_role, v_have, v_active
    FROM users WHERE user_id = p_worker;
    IF v_role IS DISTINCT FROM 'worker' OR NOT COALESCE(v_active, false) THEN
        RAISE EXCEPTION 'исполнителем может быть только действующий работник';
    END IF;
    IF v_have IS DISTINCT FROM v_need THEN
        RAISE EXCEPTION 'работник ведёт «%», заявка требует «%»', v_have, v_need;
    END IF;
    v_hours := CASE v_priority
        WHEN 'аварийный' THEN 4
        WHEN 'высокий' THEN 24
        WHEN 'обычный' THEN 48
        ELSE 72
    END;
    UPDATE requests
       SET assignee_id = p_worker,
           status = 'REDIRECTED',
           sla_due_at = COALESCE(sla_due_at, now() + make_interval(hours => v_hours))
     WHERE request_id = p_request;
END;
$$;

CREATE FUNCTION fn_worker_status(p_request integer, p_status text, p_resolution text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_status text;
    v_assignee integer;
BEGIN
    PERFORM fn_require_role(ARRAY['worker']);
    SELECT status, assignee_id INTO v_status, v_assignee FROM requests WHERE request_id = p_request;
    IF v_assignee IS NULL OR v_assignee <> fn_uid() THEN
        RAISE EXCEPTION 'это не ваша заявка';
    END IF;
    IF p_status = 'IN_WORK' AND v_status IN ('REDIRECTED', 'ON_HOLD') THEN
        UPDATE requests SET status = 'IN_WORK' WHERE request_id = p_request;
    ELSIF p_status = 'ON_HOLD' AND v_status = 'IN_WORK' THEN
        UPDATE requests SET status = 'ON_HOLD' WHERE request_id = p_request;
    ELSIF p_status = 'DONE' AND v_status = 'IN_WORK' THEN
        IF p_resolution IS NULL OR length(trim(p_resolution)) < 3 THEN
            RAISE EXCEPTION 'напишите, что сделано';
        END IF;
        UPDATE requests SET status = 'DONE', resolution = trim(p_resolution) WHERE request_id = p_request;
    ELSE
        RAISE EXCEPTION 'из статуса % нельзя перейти в %', v_status, p_status;
    END IF;
END;
$$;

CREATE FUNCTION fn_close_request(p_request integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_status text;
BEGIN
    PERFORM fn_require_role(ARRAY['master']);
    SELECT status INTO v_status FROM requests WHERE request_id = p_request;
    IF v_status IS NULL THEN
        RAISE EXCEPTION 'заявка не найдена';
    END IF;
    IF v_status <> 'DONE' THEN
        RAISE EXCEPTION 'приёмка только после статуса DONE';
    END IF;
    UPDATE requests SET status = 'CLOSED' WHERE request_id = p_request;
END;
$$;

CREATE FUNCTION fn_save_building(p_id integer, p_name text, p_address text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
BEGIN
    PERFORM fn_require_role(ARRAY['dba']);
    IF length(trim(coalesce(p_name, ''))) = 0 OR length(trim(coalesce(p_address, ''))) = 0 THEN
        RAISE EXCEPTION 'у корпуса нужны название и адрес';
    END IF;
    IF p_id IS NULL THEN
        INSERT INTO buildings (name, address) VALUES (trim(p_name), trim(p_address))
        RETURNING building_id INTO v_id;
        RETURN v_id;
    END IF;
    UPDATE buildings SET name = trim(p_name), address = trim(p_address)
     WHERE building_id = p_id RETURNING building_id INTO v_id;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'корпус не найден';
    END IF;
    RETURN v_id;
END;
$$;

CREATE FUNCTION fn_delete_building(p_id integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM fn_require_role(ARRAY['dba']);
    IF EXISTS (SELECT 1 FROM premises WHERE building_id = p_id) THEN
        RAISE EXCEPTION 'в корпусе есть помещения';
    END IF;
    DELETE FROM buildings WHERE building_id = p_id;
END;
$$;

CREATE FUNCTION fn_save_premise(
    p_id integer, p_building integer, p_entrance integer, p_number text, p_type text, p_area numeric
) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
BEGIN
    PERFORM fn_require_role(ARRAY['dba']);
    IF p_id IS NULL THEN
        INSERT INTO premises (building_id, entrance_no, number, premise_type, area_m2)
        VALUES (p_building, p_entrance, trim(p_number), p_type, p_area)
        RETURNING premise_id INTO v_id;
        RETURN v_id;
    END IF;
    UPDATE premises
       SET building_id = p_building, entrance_no = p_entrance, number = trim(p_number),
           premise_type = p_type, area_m2 = p_area
     WHERE premise_id = p_id RETURNING premise_id INTO v_id;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'помещение не найдено';
    END IF;
    RETURN v_id;
END;
$$;

CREATE FUNCTION fn_save_account(
    p_id integer, p_premise integer, p_number text, p_status text, p_opened date, p_closed date
) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
BEGIN
    PERFORM fn_require_role(ARRAY['accountant']);
    IF p_status = 'закрыт' AND p_closed IS NULL THEN
        RAISE EXCEPTION 'у закрытого счёта нужна дата закрытия';
    END IF;
    IF p_id IS NULL THEN
        INSERT INTO accounts (premise_id, account_number, status, opened_on, closed_on)
        VALUES (p_premise, trim(p_number), p_status, p_opened, p_closed)
        RETURNING account_id INTO v_id;
        RETURN v_id;
    END IF;
    UPDATE accounts
       SET premise_id = p_premise, account_number = trim(p_number), status = p_status,
           opened_on = p_opened, closed_on = p_closed
     WHERE account_id = p_id RETURNING account_id INTO v_id;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'счёт не найден';
    END IF;
    RETURN v_id;
EXCEPTION
    WHEN unique_violation THEN
        RAISE EXCEPTION 'у помещения уже есть лицевой счёт или номер занят';
END;
$$;

CREATE FUNCTION fn_save_resident(p_id integer, p_name text, p_phone text, p_benefit text, p_key text)
RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
    v_phone bytea;
BEGIN
    PERFORM fn_require_role(ARRAY['operator', 'accountant']);
    IF length(trim(coalesce(p_name, ''))) < 3 THEN
        RAISE EXCEPTION 'укажите ФИО жителя';
    END IF;
    IF p_phone IS NULL OR length(trim(p_phone)) = 0 THEN
        v_phone := NULL;
    ELSE
        v_phone := pgp_sym_encrypt(trim(p_phone), p_key);
    END IF;
    IF p_id IS NULL THEN
        INSERT INTO residents (full_name, phone_enc, benefit_category)
        VALUES (trim(p_name), v_phone, NULLIF(trim(p_benefit), ''))
        RETURNING resident_id INTO v_id;
        RETURN v_id;
    END IF;
    UPDATE residents
       SET full_name = trim(p_name),
           phone_enc = COALESCE(v_phone, phone_enc),
           benefit_category = NULLIF(trim(p_benefit), '')
     WHERE resident_id = p_id RETURNING resident_id INTO v_id;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'житель не найден';
    END IF;
    RETURN v_id;
END;
$$;

CREATE FUNCTION fn_link_resident(
    p_resident integer, p_premise integer, p_relation text, p_share numeric, p_from date, p_to date
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM fn_require_role(ARRAY['operator', 'accountant']);
    INSERT INTO resident_premises (resident_id, premise_id, relation_type, share_percent, valid_from, valid_to)
    VALUES (p_resident, p_premise, p_relation, p_share, p_from, p_to)
    ON CONFLICT (resident_id, premise_id) DO UPDATE
        SET relation_type = EXCLUDED.relation_type,
            share_percent = EXCLUDED.share_percent,
            valid_from = EXCLUDED.valid_from,
            valid_to = EXCLUDED.valid_to;
END;
$$;

CREATE FUNCTION fn_save_user(
    p_id integer, p_login text, p_password text, p_name text, p_phone text,
    p_role text, p_work_type text, p_active boolean
) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_id integer;
    v_work text;
BEGIN
    PERFORM fn_require_role(ARRAY['dba']);
    IF length(coalesce(p_password, '')) > 0 AND length(p_password) < 8 THEN
        RAISE EXCEPTION 'пароль не короче 8 символов';
    END IF;
    v_work := CASE WHEN p_role = 'worker' THEN NULLIF(p_work_type, '') ELSE NULL END;
    IF p_role = 'worker' AND v_work IS NULL THEN
        RAISE EXCEPTION 'у работника укажите вид работ';
    END IF;
    IF p_id IS NULL THEN
        IF length(coalesce(p_password, '')) < 8 THEN
            RAISE EXCEPTION 'задайте пароль';
        END IF;
        INSERT INTO users (login, password_hash, full_name, phone, role, work_type, is_active)
        VALUES (trim(p_login), crypt(p_password, gen_salt('bf', 8)), trim(p_name), NULLIF(p_phone, ''), p_role, v_work, p_active)
        RETURNING user_id INTO v_id;
        INSERT INTO user_settings (user_id) VALUES (v_id);
        RETURN v_id;
    END IF;
    IF p_id = fn_uid() AND NOT p_active THEN
        RAISE EXCEPTION 'нельзя отключить свою учётную запись';
    END IF;
    UPDATE users
       SET login = trim(p_login),
           password_hash = CASE WHEN length(coalesce(p_password, '')) = 0 THEN password_hash
                                ELSE crypt(p_password, gen_salt('bf', 8)) END,
           full_name = trim(p_name),
           phone = NULLIF(p_phone, ''),
           role = p_role,
           work_type = v_work,
           is_active = p_active
     WHERE user_id = p_id RETURNING user_id INTO v_id;
    IF v_id IS NULL THEN
        RAISE EXCEPTION 'пользователь не найден';
    END IF;
    RETURN v_id;
EXCEPTION
    WHEN unique_violation THEN
        RAISE EXCEPTION 'такой логин уже есть';
END;
$$;

CREATE FUNCTION fn_decrypt_phone(p_enc bytea, p_key text) RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN p_enc IS NULL THEN NULL ELSE pgp_sym_decrypt(p_enc, p_key) END;
$$;

CREATE VIEW v_debt AS
SELECT
    a.account_id,
    a.account_number,
    a.status AS account_status,
    b.name AS building_name,
    pr.number AS premise_number,
    pr.premise_type,
    COALESCE(SUM(e.amount) FILTER (WHERE e.entry_kind IN ('accrual', 'recalc')), 0)
      - COALESCE(SUM(e.amount) FILTER (WHERE e.entry_kind = 'payment'), 0) AS debt
FROM accounts a
JOIN premises pr ON pr.premise_id = a.premise_id
JOIN buildings b ON b.building_id = pr.building_id
LEFT JOIN entries e ON e.account_id = a.account_id
GROUP BY a.account_id, a.account_number, a.status, b.name, pr.number, pr.premise_type;

CREATE VIEW v_debt_by_building AS
SELECT building_name, round(SUM(debt), 2) AS debt, count(*) AS accounts
FROM v_debt
GROUP BY building_name
ORDER BY building_name;

CREATE VIEW v_request_stats AS
SELECT status, count(*) AS qty,
       count(*) FILTER (WHERE sla_due_at IS NOT NULL AND sla_due_at < now() AND status NOT IN ('DONE', 'CLOSED')) AS breached
FROM requests
GROUP BY status;

CREATE VIEW v_month_flow AS
SELECT per.month,
       COALESCE(SUM(e.amount) FILTER (WHERE e.entry_kind IN ('accrual', 'recalc')), 0) AS accrued,
       COALESCE(SUM(e.amount) FILTER (WHERE e.entry_kind = 'payment'), 0) AS paid
FROM periods per
LEFT JOIN entries e ON e.period_id = per.period_id
GROUP BY per.month
ORDER BY per.month;

CREATE VIEW v_open_requests AS
SELECT r.request_id, r.status, r.priority, r.work_type, r.category, r.description,
       r.sla_due_at, r.created_at, b.name AS building_name, p.number AS premise_number,
       au.full_name AS author_name, aw.full_name AS assignee_name,
       (r.sla_due_at IS NOT NULL AND r.sla_due_at < now() AND r.status NOT IN ('DONE', 'CLOSED')) AS sla_breached
FROM requests r
JOIN premises p ON p.premise_id = r.premise_id
JOIN buildings b ON b.building_id = p.building_id
JOIN users au ON au.user_id = r.author_id
LEFT JOIN users aw ON aw.user_id = r.assignee_id
WHERE r.status <> 'CLOSED';

CREATE VIEW v_current_tariffs AS
SELECT *
FROM tariffs t
WHERE t.valid_from <= CURRENT_DATE
  AND (t.valid_to IS NULL OR t.valid_to >= CURRENT_DATE);

CREATE FUNCTION fn_register_account(p_login text, p_password text, p_name text, p_phone text)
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

CREATE FUNCTION fn_dba_adjust_amount(p_entry integer, p_amount numeric, p_protocol text)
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
