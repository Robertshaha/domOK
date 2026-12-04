# -*- coding: utf-8 -*-
"""Три папки сдачи и единый PDF: титул, бланк, записка, пять приложений."""
import shutil
from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from fpdf import FPDF

import build_pz

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "Документация"
CODE = ROOT / "Текст программы"
OPS = ROOT / "Эксплуатационный пакет"
APP = ROOT / "domok"
BLANK = DOCS / "Бланк задания на КП.docx"
PDF_NAME = "09.02.07 П-4-23 Шахазизян Р.А. КП ТРЗБД.pdf"
FONT = Path(r"C:\Windows\Fonts")


def blocks(doc):
    for child in doc.element.body:
        if child.tag == qn("w:p"):
            yield Paragraph(child, doc)
        elif child.tag == qn("w:tbl"):
            yield Table(child, doc)


def paragraph_text(paragraph):
    return "".join(run.text or "" for run in paragraph.runs).strip()


def new_doc():
    doc = Document()
    section = doc.sections[0]
    section.page_width = build_pz.Mm(210)
    section.page_height = build_pz.Mm(297)
    section.left_margin = build_pz.Mm(35)
    section.right_margin = build_pz.Mm(20)
    section.top_margin = build_pz.Mm(25)
    section.bottom_margin = build_pz.Mm(20)
    section.footer.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    build_pz.add_page_number(section.footer.paragraphs[0])
    body = doc.element.body
    for child in list(body):
        if child.tag == qn("w:p"):
            body.remove(child)
            break
    return doc


def clear_page_break(paragraph_element):
    pPr = paragraph_element.find(qn("w:pPr"))
    if pPr is None:
        return
    flag = pPr.find(qn("w:pageBreakBefore"))
    if flag is not None:
        pPr.remove(flag)


def save_elements(elements, path):
    doc = new_doc()
    body = doc.element.body
    first = True
    for element in elements:
        copied = deepcopy(element)
        if first and copied.tag == qn("w:p"):
            clear_page_break(copied)
            first = False
        body.append(copied)
    doc.save(path)
    print(path)


def split_note(note_path):
    doc = Document(note_path)
    title, body, appendices = [], [], {}
    current = body
    key = None
    seen_content = False
    for block in blocks(doc):
        element = block._element
        if isinstance(block, Paragraph):
            text = paragraph_text(block)
            if text == "СОДЕРЖАНИЕ":
                seen_content = True
                current = body
            if text.startswith("ПРИЛОЖЕНИЕ "):
                key = text
                current = appendices.setdefault(key, [])
        if not seen_content:
            title.append(element)
        else:
            current.append(element)
    save_elements(title, DOCS / "Титульный лист.docx")
    names = {
        "ПРИЛОЖЕНИЕ А. СЦЕНАРИЙ РАБОТЫ ПРОГРАММЫ": "Приложение А. Сценарий работы программы.docx",
        "ПРИЛОЖЕНИЕ Б. ТЕКСТ ПРОГРАММЫ": "Приложение Б. Текст программы.docx",
        "ПРИЛОЖЕНИЕ В. РЕЗУЛЬТАТЫ ИСПЫТАНИЙ": "Приложение В. Результаты испытаний.docx",
        "ПРИЛОЖЕНИЕ Г. РУКОВОДСТВО ПОЛЬЗОВАТЕЛЯ": "Приложение Г. Руководство пользователя.docx",
        "ПРИЛОЖЕНИЕ Д. СКРИПТ БАЗЫ ДАННЫХ": "Приложение Д. Скрипт базы данных.docx",
    }
    for heading, filename in names.items():
        if heading not in appendices:
            raise SystemExit("в записке нет раздела: " + heading)
        save_elements(appendices[heading], DOCS / filename)


def copy_code():
    if CODE.exists():
        shutil.rmtree(CODE)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".tools", "backups", "*.log")
    for folder in ("db", "services", "web", "tests", "samples", "docs"):
        source = APP / folder
        if source.exists():
            shutil.copytree(source, CODE / folder, ignore=ignore)
    for name in ("docker-compose.yml", "README.md", "start_local.ps1", "Запуск.bat", ".gitignore"):
        source = APP / name
        if source.exists():
            shutil.copy2(source, CODE / name)


def write_ops():
    OPS.mkdir(exist_ok=True)
    doc = new_doc()
    build_pz.paragraph(doc, "ЭКСПЛУАТАЦИОННЫЙ ПАКЕТ", center=True, bold=True, indent=False, page_break=False)
    build_pz.paragraph(doc, "ЖК «ДомОК+»", center=True, indent=False, space_after=12)
    build_pz.h2(doc, "Где открыт ресурс")
    build_pz.body(doc, "Стенд запущен на этом компьютере. Ссылка для входа: http://127.0.0.1:8080. Перед показом открывают папку проекта и запускают start_local.ps1, затем в браузере обновляют страницу. В интернет сайт не выкладывался: база и страницы работают локально, это и есть размещённый учебный ресурс.")
    build_pz.h2(doc, "Пароль всех ролей")
    build_pz.body(doc, "Пароль одной строкой для каждой учебной записи: Demo2026!")
    build_pz.table(
        doc,
        "Таблица 1 – Вход по ролям",
        ["Логин", "Роль", "Пароль", "Что открывается"],
        [
            ["admin.volkov", "администратор", "Demo2026!", "сотрудники, корпуса, помещения, журнал, копии"],
            ["buh.orlova", "бухгалтер", "Demo2026!", "тарифы, сроки, новый счёт, обмен"],
            ["op.morozova", "оператор", "Demo2026!", "заявка, показание, житель"],
            ["master.lebedev", "мастер", "Demo2026!", "назначение и приёмка"],
            ["work.plumber", "работник, сантехника", "Demo2026!", "свои заявки"],
            ["work.electric", "работник, электрика", "Demo2026!", "свои заявки"],
            ["work.clean", "работник, клининг", "Demo2026!", "свои заявки"],
        ],
    )
    build_pz.body(doc, "На первом экране сайта этих логинов нет. Их вводят в форму «Вход». Регистрация создаёт новую выключенную запись: роль и включение делает только администратор. 2 декабря 2026 года меню и кнопки сверены с функциями базы: администратор ведёт корпуса и помещения и не пишет тариф, счёт и файл оплат; бухгалтер пишет ставку, срок и счёт; оператор пишет заявку, показание и жителя.")
    doc.save(OPS / "Ссылка, логины и пароли.docx")

    demo = new_doc()
    build_pz.paragraph(demo, "ДЕМОНСТРАЦИЯ ПО РОЛЯМ", center=True, bold=True, indent=False, page_break=False)
    build_pz.paragraph(demo, "Как работает ДомОК+ под каждой ролью", center=True, indent=False, space_after=12)
    build_pz.body(demo, "Адрес: http://127.0.0.1:8080. Пароль каждой записи ниже — Demo2026!. Показ идёт по кругу: сначала администратор, потому что он включает людей и держит базу, затем бухгалтер, оператор, мастер и три работника.")
    steps = [
        ("1. Администратор — admin.volkov",
         "Войти. Открывается «Администрирование», а не чужой список паролей. Видны карточки «Всего записей», «Ждут включения» и «Ролей: 5». Если на первом экране кто-то нажал «Зарегистрироваться», его строка помечена «ждёт». «Править» включает запись и ставит роль. Свою запись выключить нельзя. «Проверить запрет» показывает отказ базы: роль оператора не пишет тариф. «Аварийная правка» без номера протокола не записывается. В «Корпусах» показать «Новый корпус», «Править» и «Удалить»: корпус с квартирами не удаляется. В «Помещениях» есть «Новое помещение». В «Тарифах» и «Лицевых счетах» кнопок записи нет, это не поломка. Дальше «Журнал» и «Копии»: «Снять копию», файл в списке, текст журнала внутри рамки."),
        ("2. Бухгалтер — buh.orlova",
         "Войти. Открыть «Тарифы». На экране две строки содержания жилья: 42,50 до 30.06.2026 и 46,80 с 01.07.2026. «Новая ставка» с пересекающимися датами не сохраняется, обе старые строки остаются. Открыть «Сроки». У декабря 2026 есть «Рассчитать» и «Закрыть», у октября и ноября этих кнопок нет. «Закрыть» до расчёта сервер не выполняет. «Рассчитать» на защите не нажимают: в декабре четыре показания и нет начислений, долг в записке 14 853,36 рубля. Повторный расчёт уже посчитанного месяца новые строки не пишет. В «Лицевых счетах» есть «Новый счёт». В «Жителях» есть «Новый житель» и «Поселить». В «Обмене» разобрать CSV и показать, что файл с неизвестным счётом не меняет долг."),
        ("3. Оператор — op.morozova",
         "Войти. Открыть «Заявки» и создать обращение: помещение, вид работ, приоритет, текст. Статус новой заявки — NEW. Открыть «Операции» и внести показание датой внутри 1–25 декабря. Показание меньше предыдущего сервер отклоняет. В «Жителях» есть «Новый житель» и «Поселить». Пункт «Тарифы» открывается, кнопки «Новая ставка» нет. Раздела копий нет."),
        ("4. Мастер — master.lebedev",
         "Войти. Открыть заявку оператора и нажать «Назначить». В списке только работник того вида работ, который указан в заявке. Назначение электрика на сантехнику не записывается. Кнопка «Принять» появляется только когда работник уже поставил DONE. До этого CLOSED не ставится."),
        ("5. Работник — work.plumber, work.electric, work.clean",
         "Войти под одним из трёх логинов. Видны только свои заявки. «В работу» переводит REDIRECTED или паузу в IN_WORK. «Пауза» и «Сделано» видны только из IN_WORK. «Сделано» требует текст не короче трёх символов. Из паузы сразу в DONE перейти нельзя. Чужая заявка кнопок не имеет. После DONE снова войти мастером и нажать «Принять»: статус станет CLOSED."),
        ("6. Что сказать про базу",
         "Десять таблиц. Помещение и лицевой счёт — один к одному. Житель и помещение — многие ко многим, это таблица resident_premises: Иванов в двух квартирах, в квартире 12 ещё и Петрова. Тариф бухгалтер не затирает: новая ставка — новая строка. Долг комплекса после учебной загрузки 14 853,36 рубля. Телефоны жителей в базе зашифрованы, пароли хранятся как хэш."),
    ]
    for title, text in steps:
        build_pz.h2(demo, title)
        build_pz.body(demo, text)
    demo.save(OPS / "Демонстрация по ролям.docx")
    print(OPS)


class Pdf(FPDF):
    def __init__(self):
        super().__init__(format="A4", unit="mm")
        self.number_pages = False
        self.pz_no = 1
        self.add_font("TNR", "", str(FONT / "times.ttf"))
        self.add_font("TNR", "B", str(FONT / "timesbd.ttf"))
        self.set_auto_page_break(True, 20)
        self.set_margins(35, 25, 20)

    def footer(self):
        if not self.number_pages:
            return
        self.pz_no += 1
        self.set_y(-12)
        self.set_font("TNR", "", 12)
        self.cell(0, 8, str(self.pz_no), align="C")


def html_escape(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def write_paragraph(pdf, paragraph, skip_break=False):
    text = paragraph_text(paragraph)
    if not text:
        return
    bold = any(run.bold for run in paragraph.runs)
    center = paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER
    size = 14
    if paragraph.runs and paragraph.runs[0].font.size:
        size = int(paragraph.runs[0].font.size.pt)
    if paragraph.paragraph_format.page_break_before and not skip_break:
        pdf.add_page()
    pdf.set_font("TNR", "B" if bold else "", size)
    height = max(size * 0.52, 6)
    try:
        indent = paragraph.paragraph_format.first_line_indent
        use_indent = (not center) and indent is not None and getattr(indent, "cm", 0) > 0.2
    except Exception:
        use_indent = False
    if use_indent:
        pdf.set_x(pdf.l_margin + 12.5)
    pdf.multi_cell(0, height, text, align="C" if center else "J", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(0.6)


def write_table(pdf, table):
    rows = [[cell.text.replace("\n", " ").strip() for cell in row.cells] for row in table.rows]
    if not rows:
        return
    width = pdf.w - pdf.l_margin - pdf.r_margin
    cols = max(len(row) for row in rows)
    col_w = width / cols
    pdf.set_font("TNR", "", 10)
    for index, row in enumerate(rows):
        pdf.set_font("TNR", "B" if index == 0 else "", 10)
        height = 6
        for cell in row:
            lines = max(1, int(len(cell) / 28) + 1)
            height = max(height, 5 * lines)
        if pdf.get_y() + height > pdf.h - 20:
            pdf.add_page()
        x0, y0 = pdf.get_x(), pdf.get_y()
        x = x0
        for cell in row:
            pdf.rect(x, y0, col_w, height)
            pdf.set_xy(x + 1, y0 + 1)
            pdf.multi_cell(col_w - 2, 4.5, cell or " ", border=0, new_x="RIGHT", new_y="TOP")
            x += col_w
        pdf.set_xy(x0, y0 + height)
    pdf.ln(2)


def write_document(pdf, path, skip_until=None):
    doc = Document(path)
    started = skip_until is None
    first = True
    for block in blocks(doc):
        if isinstance(block, Paragraph):
            text = paragraph_text(block)
            if not started:
                if text == skip_until:
                    started = True
                else:
                    continue
            write_paragraph(pdf, block, skip_break=first)
            first = False
        elif started:
            write_table(pdf, block)


def build_pdf():
    pdf = Pdf()
    pdf.add_page()
    write_document(pdf, DOCS / "Титульный лист.docx")
    pdf.number_pages = False
    pdf.add_page()
    write_document(pdf, BLANK)
    pdf.add_page()
    pdf.number_pages = True
    pdf.pz_no = 1
    write_document(pdf, DOCS / "Пояснительная записка.docx", skip_until="СОДЕРЖАНИЕ")
    target = DOCS / PDF_NAME
    pdf.output(str(target))
    print(target, target.stat().st_size)


def cleanup_old_appendix():
    old = DOCS / "Приложение Г. Скрипт базы данных"
    if old.exists():
        shutil.rmtree(old)


def main():
    DOCS.mkdir(exist_ok=True)
    build_pz.build()
    split_note(DOCS / "Пояснительная записка.docx")
    if not BLANK.exists():
        raise SystemExit("нет бланка задания")
    copy_code()
    write_ops()
    cleanup_old_appendix()
    build_pdf()


if __name__ == "__main__":
    main()
