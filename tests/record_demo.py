# -*- coding: utf-8 -*-
"""Два ролика эксплуатации. Декабрь не считается, оплаты не пишутся."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8080"
OUT = Path(r"C:\Users\Robert\Desktop\соколова\Эксплуатационный пакет")
PASSWORD = "Demo2026!"
REQUEST = "Видео: течёт кран в квартире 12"


def pause(page, ms=1600):
    page.wait_for_timeout(ms)


def wait_text(page, selector):
    page.wait_for_function(
        """selector => {
            const node = document.querySelector(selector);
            return node && node.textContent.trim().length > 0;
        }""",
        arg=selector,
        timeout=15000,
    )


def caption(page, text):
    page.evaluate(
        """text => {
            let bar = document.getElementById('demo-cap');
            if (!bar) {
                bar = document.createElement('div');
                bar.id = 'demo-cap';
                bar.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:99999;background:#14362b;color:#fffdf8;font:18px Georgia,serif;padding:10px 16px';
                document.body.appendChild(bar);
            }
            bar.textContent = text;
        }""",
        text,
    )


def open_section(page, href, title):
    page.locator(f'a[href="{href}"]').click()
    page.locator("h1").filter(has_text=title).wait_for(timeout=15000)
    caption(page, title)
    pause(page)


def login(page, user, who):
    page.goto(BASE + "/#login")
    page.wait_for_selector("#login-form")
    caption(page, f"Вход: {who}")
    pause(page, 800)
    page.fill('input[name="login"]', user)
    page.fill('input[name="password"]', PASSWORD)
    page.locator("#login-form button[type=submit]").click()
    page.locator("aside").wait_for(timeout=15000)
    caption(page, who)
    pause(page)


def logout(page):
    page.locator("#logout").click()
    page.wait_for_selector("#login-form")
    pause(page, 700)


def close_modal(page):
    page.locator("#modal-close").click()
    page.locator("#modal-form").wait_for(state="hidden", timeout=5000)
    pause(page, 600)


def record(browser, name, steps):
    folder = OUT / "_video_tmp"
    folder.mkdir(exist_ok=True)
    context = browser.new_context(
        viewport={"width": 1280, "height": 720},
        record_video_dir=str(folder),
        record_video_size={"width": 1280, "height": 720},
        locale="ru-RU",
    )
    page = context.new_page()
    page.on("dialog", lambda dialog: dialog.accept())
    try:
        steps(page)
    finally:
        video = page.video.path()
        context.close()
    webm = Path(video)
    target = OUT / name
    webm.replace(target)
    print(target, target.stat().st_size)


def part_admin(page):
    page.goto(BASE)
    page.wait_for_selector("#login-form")
    caption(page, "ДомОК+. Часть 1. Администратор и бухгалтер. Стенд http://127.0.0.1:8080")
    pause(page, 2200)
    page.locator('a[href="#register"]').click()
    page.wait_for_selector("#register-form")
    caption(page, "Регистрация создаёт выключенную запись. Роль назначает администратор.")
    pause(page, 2200)
    page.locator('a[href="#login"]').click()
    page.wait_for_selector("#login-form")
    login(page, "admin.volkov", "Администратор Волков. Открываются сотрудники.")
    pause(page, 1800)
    page.locator("#role-check").click()
    wait_text(page, "#role-result")
    caption(page, "Проверка прав: роль оператора в базе не записывает тариф.")
    pause(page, 2200)
    page.locator("#adjust-form input[name=entry_id]").fill("1")
    page.locator("#adjust-form input[name=amount]").fill("10")
    page.locator("#adjust-form input[name=protocol]").fill("1")
    page.locator("#adjust-form button[type=submit]").click()
    wait_text(page, "#adjust-error")
    caption(page, "Короткий номер протокола база не принимает. Сумма закрытого месяца не меняется.")
    pause(page, 2200)
    open_section(page, "#buildings", "Корпуса")
    page.locator("#create").click()
    page.wait_for_selector("#modal-form")
    page.fill('input[name="name"]', "Корпус видео")
    page.fill('input[name="address"]', "ул. Проверочная, 9")
    caption(page, "Администратор заводит корпус и тут же удаляет пустой.")
    page.locator("#modal-form button[type=submit]").click()
    page.locator("tr", has_text="Корпус видео").wait_for(timeout=10000)
    pause(page, 1400)
    page.locator("tr", has_text="Корпус видео").locator("button", has_text="Удалить").click()
    page.locator("tr", has_text="Корпус видео").wait_for(state="hidden", timeout=10000)
    pause(page, 1200)
    open_section(page, "#premises", "Помещения")
    caption(page, "Новое помещение заводит только администратор.")
    pause(page, 1600)
    open_section(page, "#tariffs", "Тарифы")
    caption(page, "Список тарифов виден. Кнопки «Новая ставка» у администратора нет.")
    pause(page, 2000)
    open_section(page, "#accounts", "Лицевые")
    caption(page, "Лицевые счета. Кнопки «Новый счёт» нет: счёт открывает бухгалтер.")
    pause(page, 1800)
    open_section(page, "#periods", "Сроки")
    caption(page, "Декабрь открыт. Рассчитать и закрыть может только бухгалтер.")
    pause(page, 2000)
    open_section(page, "#audit", "Журнал")
    pause(page, 1600)
    open_section(page, "#backup", "Резервные")
    caption(page, "Копии снимает отдельный сервис. Журнал копий остаётся внутри рамки.")
    pause(page, 2000)
    open_section(page, "#settings", "Настройки")
    caption(page, "Настройки хранятся на сервере. Здесь же десять сочетаний клавиш.")
    pause(page, 1800)
    logout(page)
    login(page, "buh.orlova", "Бухгалтер Орлова.")
    page.locator('a[href="#home"]').click()
    page.locator("h1", has_text="Сводка").wait_for()
    caption(page, "Сводка: долг комплекса, диаграммы по корпусам, месяцам и заявкам.")
    pause(page, 2400)
    open_section(page, "#tariffs", "Тарифы")
    caption(page, "Две ставки содержания: 42,50 до 30.06.2026 и 46,80 с 01.07.2026.")
    pause(page, 2000)
    page.locator("#create").click()
    page.wait_for_selector("#modal-form")
    page.fill('input[name="service_name"]', "Содержание жилья")
    page.fill('input[name="unit"]', "м2")
    page.fill('input[name="rate"]', "46.80")
    page.fill('input[name="valid_from"]', "2026-07-01")
    page.locator("#modal-form button[type=submit]").click()
    wait_text(page, "#modal-error")
    caption(page, "Пересечение срока отклонено. Старые строки 42,50 и 46,80 остаются.")
    pause(page, 2400)
    close_modal(page)
    open_section(page, "#periods", "Сроки")
    caption(page, "У декабря есть «Рассчитать» и «Закрыть». На защите их не нажимают: долг в записке не должен вырасти.")
    pause(page, 2400)
    open_section(page, "#accounts", "Лицевые")
    page.locator("#create").click()
    wait_text(page, ".error")
    caption(page, "Свободных помещений нет: второй счёт на ту же квартиру база не откроет.")
    pause(page, 2000)
    open_section(page, "#residents", "Жители")
    caption(page, "Иванов в двух помещениях. Доля больше нуля и не больше 100.")
    pause(page, 2000)
    page.locator("#link-resident").click()
    page.wait_for_selector("#modal-form")
    page.fill('input[name="share_percent"]', "0")
    page.locator("#modal-form button[type=submit]").click()
    wait_text(page, "#modal-error")
    caption(page, "Нулевая доля не записывается.")
    pause(page, 2000)
    close_modal(page)
    open_section(page, "#exchange", "Обмен")
    caption(page, "Бухгалтер разбирает CSV оплат. Неизвестный счёт отменяет весь файл.")
    pause(page, 2000)
    logout(page)
    caption(page, "Часть 1 закончена. Администратор ведёт людей и базу, бухгалтер ведёт деньги.")
    pause(page, 1800)


def part_work(page):
    page.goto(BASE)
    page.wait_for_selector("#login-form")
    caption(page, "ДомОК+. Часть 2. Оператор, мастер и работники.")
    pause(page, 1800)
    login(page, "op.morozova", "Оператор Морозова.")
    open_section(page, "#requests", "Заявки")
    page.locator("#create").click()
    page.wait_for_selector("#modal-form")
    page.fill('input[name="premise_id"]', "1")
    page.select_option('select[name="work_type"]', "сантехника")
    page.fill('input[name="category"]', "сантехника")
    page.select_option('select[name="priority"]', "обычный")
    page.fill("textarea[name=description]", REQUEST)
    caption(page, "Оператор создаёт заявку: квартира 12, сантехника.")
    page.locator("#modal-form button[type=submit]").click()
    page.locator("tr", has_text=REQUEST).wait_for(timeout=10000)
    pause(page, 1800)
    open_section(page, "#entries", "Операции")
    page.locator("#reading").click()
    page.wait_for_selector("#modal-form")
    page.fill('input[name="reading_date"]', "2026-12-26")
    page.fill('input[name="reading_value"]', "1")
    page.locator("#modal-form button[type=submit]").click()
    wait_text(page, "#modal-error")
    caption(page, "26 декабря вне окна показаний. Строка не записана, декабрьских показаний по-прежнему четыре.")
    pause(page, 2400)
    close_modal(page)
    open_section(page, "#residents", "Жители")
    caption(page, "У оператора есть «Новый житель» и «Поселить».")
    pause(page, 1600)
    open_section(page, "#tariffs", "Тарифы")
    caption(page, "Тарифы оператор видит. Кнопки «Новая ставка» нет.")
    pause(page, 1600)
    logout(page)
    login(page, "master.lebedev", "Мастер Лебедев назначает сантехника.")
    open_section(page, "#requests", "Заявки")
    page.locator("tr", has_text=REQUEST).locator("button", has_text="Назначить").click()
    page.wait_for_selector("#modal-form")
    pause(page, 800)
    page.locator("#modal-form button[type=submit]").click()
    page.locator("tr", has_text=REQUEST).locator("text=REDIRECTED").wait_for(timeout=10000)
    caption(page, "Заявка назначена. Статус REDIRECTED. Электрика на сантехнику мастер поставить не может.")
    pause(page, 2000)
    logout(page)
    login(page, "work.plumber", "Сантехник Кузнецов. Видна только своя заявка.")
    open_section(page, "#requests", "Заявки")
    pause(page, 1200)
    page.locator("tr", has_text=REQUEST).locator("button", has_text="В работу").click()
    page.locator("#modal-form button[type=submit]").click()
    page.locator("tr", has_text=REQUEST).locator("text=IN_WORK").wait_for(timeout=10000)
    caption(page, "В работу. Статус IN_WORK.")
    pause(page, 1400)
    page.locator("tr", has_text=REQUEST).locator("button", has_text="Пауза").click()
    page.locator("#modal-form button[type=submit]").click()
    page.locator("tr", has_text=REQUEST).locator("text=ON_HOLD").wait_for(timeout=10000)
    caption(page, "Пауза. Кнопки «Сделано» нет, пока заявка не вернётся в работу.")
    pause(page, 1800)
    page.locator("tr", has_text=REQUEST).locator("button", has_text="В работу").click()
    page.locator("#modal-form button[type=submit]").click()
    page.locator("tr", has_text=REQUEST).locator("text=IN_WORK").wait_for(timeout=10000)
    pause(page, 800)
    page.locator("tr", has_text=REQUEST).locator("button", has_text="Сделано").click()
    page.fill("textarea[name=resolution]", "Заменил прокладку крана")
    page.locator("#modal-form button[type=submit]").click()
    page.locator("tr", has_text=REQUEST).locator("text=DONE").wait_for(timeout=10000)
    caption(page, "Сделано. Текст результата записан, статус DONE.")
    pause(page, 1800)
    logout(page)
    login(page, "master.lebedev", "Мастер принимает заявку только после DONE.")
    open_section(page, "#requests", "Заявки")
    page.locator("tr", has_text=REQUEST).locator("button", has_text="Принять").click()
    page.locator("tr", has_text=REQUEST).locator("text=CLOSED").wait_for(timeout=10000)
    caption(page, "Приёмка. Статус CLOSED.")
    pause(page, 1800)
    logout(page)
    login(page, "work.electric", "Электрик Белов. Чужой заявки в списке нет.")
    open_section(page, "#requests", "Заявки")
    pause(page, 1800)
    logout(page)
    login(page, "work.clean", "Клининг Сорокина. Тоже только свои заявки.")
    open_section(page, "#requests", "Заявки")
    pause(page, 1600)
    logout(page)
    caption(page, "Часть 2 закончена. Заявка прошла путь от оператора до приёмки мастера.")
    pause(page, 1800)


def cleanup():
    psql = Path(os.environ["LOCALAPPDATA"]) / "domok-pg" / "pgsql" / "bin" / "psql.exe"
    sql = (
        "DELETE FROM requests WHERE description = 'Видео: течёт кран в квартире 12'; "
        "DELETE FROM buildings WHERE name = 'Корпус видео';"
    )
    subprocess.run(
        [str(psql), "-h", "127.0.0.1", "-p", "15432", "-U", "domok_owner", "-d", "domok", "-c", sql],
        check=False,
    )


def main():
    OUT.mkdir(exist_ok=True)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            record(browser, "01 Администратор и бухгалтер.webm", part_admin)
            record(browser, "02 Оператор, мастер и работники.webm", part_work)
            browser.close()
    finally:
        cleanup()
        tmp = OUT / "_video_tmp"
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("FAIL", error, file=sys.stderr)
        raise
