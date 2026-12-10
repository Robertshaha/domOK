-- Учебные данные ЖК «ДомОК+». Пароль всех сотрудников: Demo2026!
-- Телефоны жителей лежат в phone_enc, ключ стенда domok-phone-key.

INSERT INTO users (user_id, login, password_hash, full_name, phone, role, work_type) VALUES
    (1, 'op.morozova', crypt('Demo2026!', gen_salt('bf', 8)), 'Морозова Нина Сергеевна', '79031110001', 'operator', NULL),
    (2, 'master.lebedev', crypt('Demo2026!', gen_salt('bf', 8)), 'Лебедев Павел Игоревич', '79031110002', 'master', NULL),
    (3, 'work.plumber', crypt('Demo2026!', gen_salt('bf', 8)), 'Кузнецов Олег Викторович', '79031110003', 'worker', 'сантехника'),
    (4, 'work.electric', crypt('Demo2026!', gen_salt('bf', 8)), 'Белов Артём Сергеевич', '79031110004', 'worker', 'электрика'),
    (5, 'work.clean', crypt('Demo2026!', gen_salt('bf', 8)), 'Сорокина Мария Павловна', '79031110005', 'worker', 'клининг'),
    (6, 'buh.orlova', crypt('Demo2026!', gen_salt('bf', 8)), 'Орлова Елена Дмитриевна', '79031110006', 'accountant', NULL),
    (7, 'admin.volkov', crypt('Demo2026!', gen_salt('bf', 8)), 'Волков Игорь Николаевич', '79031110007', 'dba', NULL),
    (8, 'blocked.petrov', crypt('Demo2026!', gen_salt('bf', 8)), 'Петров Иван Сергеевич', '79031110008', 'operator', NULL);

UPDATE users
   SET is_blocked = true,
       is_active = false,
       block_reason = 'учебная блокировка: нарушение дисциплины',
       blocked_at = now(),
       blocked_by = 7
 WHERE login = 'blocked.petrov';

SELECT setval(pg_get_serial_sequence('users', 'user_id'), (SELECT MAX(user_id) FROM users));

INSERT INTO user_settings (user_id) SELECT user_id FROM users;

SELECT set_config('app.user_id', '7', false);
SELECT set_config('app.role', 'dba', false);

INSERT INTO buildings (building_id, name, address) VALUES
    (1, 'Корпус А', 'ул. Сосновая, д. 4, корп. 1'),
    (2, 'Корпус Б', 'ул. Сосновая, д. 4, корп. 2');
SELECT setval(pg_get_serial_sequence('buildings', 'building_id'), 2);

INSERT INTO premises (premise_id, building_id, entrance_no, number, premise_type, area_m2) VALUES
    (1, 1, 1, '12', 'жилое', 54.30),
    (2, 1, 1, '15', 'жилое', 38.00),
    (3, 1, 2, '21', 'жилое', 72.40),
    (4, 2, 1, '3', 'жилое', 45.10),
    (5, 2, 1, 'Н1', 'нежилое', 28.00);
SELECT setval(pg_get_serial_sequence('premises', 'premise_id'), 5);

SELECT set_config('app.user_id', '6', false);
SELECT set_config('app.role', 'accountant', false);

INSERT INTO accounts (account_id, premise_id, account_number, status, opened_on) VALUES
    (1, 1, 'ЛС-00012', 'открыт', DATE '2026-01-15'),
    (2, 2, 'ЛС-00015', 'открыт', DATE '2026-01-15'),
    (3, 3, 'ЛС-00021', 'открыт', DATE '2026-01-15'),
    (4, 4, 'ЛС-20003', 'открыт', DATE '2026-02-01'),
    (5, 5, 'ЛС-200Н1', 'открыт', DATE '2026-02-01');
SELECT setval(pg_get_serial_sequence('accounts', 'account_id'), 5);

INSERT INTO residents (resident_id, full_name, phone_enc, benefit_category) VALUES
    (1, 'Иванов Пётр Алексеевич', pgp_sym_encrypt('79035551012', 'domok-phone-key'), 'ветеран'),
    (2, 'Петрова Анна Сергеевна', pgp_sym_encrypt('79035551015', 'domok-phone-key'), NULL),
    (3, 'Сидоров Кирилл Олегович', pgp_sym_encrypt('79035551021', 'domok-phone-key'), NULL),
    (4, 'Николаева Ольга Ивановна', pgp_sym_encrypt('79035552003', 'domok-phone-key'), NULL);
SELECT setval(pg_get_serial_sequence('residents', 'resident_id'), 4);

INSERT INTO resident_premises (resident_id, premise_id, relation_type, share_percent, valid_from) VALUES
    (1, 1, 'собственник', 60, DATE '2026-01-15'),
    (2, 1, 'собственник', 40, DATE '2026-01-15'),
    (1, 2, 'собственник', 100, DATE '2026-03-01'),
    (3, 3, 'проживающий', 100, DATE '2026-01-15'),
    (4, 4, 'собственник', 100, DATE '2026-02-01');

DO $$
DECLARE
    v_hold integer;
    v_hvs integer;
    v_ee integer;
    v_comm integer;
    v_comm_old integer;
    v_oct integer;
    v_nov integer;
    v_dec integer;
    v_bal numeric;
    r record;
BEGIN
    PERFORM set_config('app.user_id', '6', false);
    PERFORM set_config('app.role', 'accountant', false);

    v_comm_old := fn_create_tariff('Содержание жилья', 'м2', 42.50, NULL, 'жилое', DATE '2026-01-01', DATE '2026-06-30');
    v_hold := fn_create_tariff('Содержание жилья', 'м2', 46.80, NULL, 'жилое', DATE '2026-07-01', NULL);
    v_comm := fn_create_tariff('Содержание помещения', 'м2', 90.00, NULL, 'нежилое', DATE '2026-01-01', NULL);
    v_hvs := fn_create_tariff('Холодная вода', 'м3', 56.12, 4.5, 'жилое', DATE '2026-01-01', NULL);
    v_ee := fn_create_tariff('Электроэнергия', 'кВт·ч', 6.43, 80, 'жилое', DATE '2026-01-01', NULL);

    v_oct := fn_save_period(NULL, DATE '2026-10-01', DATE '2026-10-01', DATE '2026-10-25', DATE '2026-11-10');
    v_nov := fn_save_period(NULL, DATE '2026-11-01', DATE '2026-11-01', DATE '2026-11-25', DATE '2026-12-10');
    v_dec := fn_save_period(NULL, DATE '2026-12-01', DATE '2026-12-01', DATE '2026-12-25', DATE '2027-01-10');

    PERFORM fn_add_reading(1, v_hvs, DATE '2026-10-10', 'W-12', 100);
    PERFORM fn_add_reading(1, v_ee, DATE '2026-10-10', 'E-12', 1000);
    PERFORM fn_add_reading(2, v_hvs, DATE '2026-10-10', 'W-15', 40);
    PERFORM fn_add_reading(2, v_ee, DATE '2026-10-10', 'E-15', 500);
    PERFORM fn_add_reading(3, v_hvs, DATE '2026-10-10', 'W-21', 10);
    PERFORM fn_add_reading(3, v_ee, DATE '2026-10-10', 'E-21', 800);
    PERFORM fn_add_reading(4, v_hvs, DATE '2026-10-10', 'W-03', 60);
    PERFORM fn_add_reading(4, v_ee, DATE '2026-10-10', 'E-03', 400);
    CALL sp_calculate_period(v_oct);
    FOR r IN SELECT account_id FROM accounts LOOP
        v_bal := fn_account_balance(r.account_id);
        IF v_bal > 0 THEN
            PERFORM fn_register_payment(r.account_id, v_oct, v_bal, 'оплата октября', NULL);
        END IF;
    END LOOP;
    CALL sp_close_period(v_oct);

    PERFORM fn_add_reading(1, v_hvs, DATE '2026-11-12', 'W-12', 108);
    PERFORM fn_add_reading(1, v_ee, DATE '2026-11-12', 'E-12', 1180);
    PERFORM fn_add_reading(2, v_hvs, DATE '2026-11-12', 'W-15', 47);
    PERFORM fn_add_reading(2, v_ee, DATE '2026-11-12', 'E-15', 560);
    PERFORM fn_add_reading(3, v_hvs, DATE '2026-11-12', 'W-21', 80);
    PERFORM fn_add_reading(3, v_ee, DATE '2026-11-12', 'E-21', 860);
    PERFORM fn_add_reading(4, v_hvs, DATE '2026-11-12', 'W-03', 66);
    PERFORM fn_add_reading(4, v_ee, DATE '2026-11-12', 'E-03', 450);
    CALL sp_calculate_period(v_nov);
    PERFORM fn_register_payment(1, v_nov, round(fn_account_balance(1) / 2, 2), 'частичная оплата ноября', NULL);
    PERFORM fn_register_payment(4, v_nov, fn_account_balance(4), 'оплата ноября', NULL);
    CALL sp_close_period(v_nov);

    PERFORM fn_add_reading(1, v_hvs, DATE '2026-12-01', 'W-12', 112);
    PERFORM fn_add_reading(1, v_ee, DATE '2026-12-01', 'E-12', 1300);
    PERFORM fn_add_reading(3, v_hvs, DATE '2026-12-01', 'W-21', 86);
    PERFORM fn_add_reading(3, v_ee, DATE '2026-12-01', 'E-21', 910);

    PERFORM set_config('app.user_id', '1', false);
    PERFORM set_config('app.role', 'operator', false);
    PERFORM fn_create_request(1, 'сантехника', 'сантехника', 'высокий', 'Течь под мойкой на кухне');
    PERFORM fn_create_request(2, 'сантехника', 'сантехника', 'обычный', 'Слабый напор холодной воды');
    PERFORM fn_create_request(3, 'электрика', 'электрика', 'аварийный', 'Нет света в комнате');
    PERFORM fn_create_request(4, 'клининг', 'клининг', 'низкий', 'Уборка мест общего пользования, 1 этаж');
    PERFORM fn_create_request(1, 'электрика', 'электрика', 'обычный', 'Мигает лампа в прихожей');

    PERFORM set_config('app.user_id', '2', false);
    PERFORM set_config('app.role', 'master', false);
    PERFORM fn_assign_request(2, 3);
    PERFORM fn_assign_request(3, 4);
    PERFORM fn_assign_request(4, 5);
    PERFORM fn_assign_request(5, 4);

    PERFORM set_config('app.user_id', '4', false);
    PERFORM set_config('app.role', 'worker', false);
    PERFORM fn_worker_status(3, 'IN_WORK', NULL);
    PERFORM fn_worker_status(3, 'DONE', 'Заменён автомат в щитке, свет есть');
    PERFORM fn_worker_status(5, 'IN_WORK', NULL);

    PERFORM set_config('app.user_id', '5', false);
    PERFORM set_config('app.role', 'worker', false);
    PERFORM fn_worker_status(4, 'IN_WORK', NULL);
    PERFORM fn_worker_status(4, 'ON_HOLD', NULL);

    PERFORM set_config('app.user_id', '2', false);
    PERFORM set_config('app.role', 'master', false);
    PERFORM fn_close_request(3);
END;
$$;
