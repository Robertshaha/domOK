const state = { token: localStorage.getItem("domok_token") || "", user: null, settings: { theme: "light", date_format: "DD.MM.YYYY", page_size: 10, saved_filters: {} }, route: "home", modal: null, error: "", notice: "", pageError: "", authMode: "login", staff: [], houses: [] };

const NAV = [
  ["home", "Сводка", "*"],
  ["users", "Сотрудники", "dba"],
  ["audit", "Журнал", "dba"],
  ["backup", "Копии", "dba"],
  ["buildings", "Корпуса", "dba,accountant,operator,master"],
  ["premises", "Помещения", "dba,accountant,operator,master"],
  ["accounts", "Лицевые счета", "dba,accountant,operator,master"],
  ["residents", "Жители", "dba,accountant,operator,master"],
  ["tariffs", "Тарифы", "accountant,dba,operator,master"],
  ["periods", "Сроки", "accountant,dba"],
  ["entries", "Операции", "accountant,operator,dba"],
  ["requests", "Заявки", "operator,master,worker,dba"],
  ["exchange", "Обмен", "accountant,dba"],
  ["settings", "Настройки", "*"]
];

function allowed(spec) {
  if (spec === "*") return true;
  return spec.split(",").includes(state.user?.role);
}

async function api(path, options = {}, service) {
  const headers = options.headers || {};
  if (state.token) headers.Authorization = "Bearer " + state.token;
  if (options.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }
  let response;
  try {
    response = await fetch((service || "") + path, { ...options, headers, signal: AbortSignal.timeout(12000) });
  } catch {
    throw new Error("Сервер не отвечает. Запустите start_local.ps1 и обновите страницу.");
  }
  const text = await response.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch { data = { text }; }
  if (!response.ok) throw new Error(data.error || data.detail || "ошибка запроса");
  return data.text !== undefined && data.rows === undefined && !data.ok && !data.token ? data : data;
}

function fmt(value) {
  if (!value) return "";
  const text = String(value).slice(0, 10);
  if (state.settings.date_format === "YYYY-MM-DD") return text;
  const [y, m, d] = text.split("-");
  return d && m && y ? `${d}.${m}.${y}` : text;
}
function money(value) { return Number(value || 0).toLocaleString("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
function h(text) { return String(text ?? "").replace(/[&<>"]/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch])); }

function shell(body) {
  const nav = NAV.filter(item => allowed(item[2])).map(item =>
    `<a href="#${item[0]}" class="${state.route === item[0] ? "active" : ""}">${item[1]}</a>`
  ).join("");
  return `<div class="shell">
    <aside class="side">
      <p class="kicker">Жилой комплекс</p>
      <div class="mark">Дом<span>ОК</span>+</div>
      <p class="addr">ул. Сосновая, д. 4</p>
      <div class="who"><b>${h(state.user.full_name)}</b><span>${roleName(state.user.role)}</span></div>
      <nav>${nav}</nav>
      <button type="button" id="logout" class="btn ghost">Выйти</button>
    </aside>
    <section class="main">${state.pageError ? `<p class="error">${h(state.pageError)}</p>` : ""}${body}</section>
  </div>${state.modal || ""}`;
}
function roleName(role) {
  return { operator: "оператор", master: "мастер", worker: "работник", accountant: "бухгалтер", dba: "администратор" }[role] || role;
}
function field(name, label, type = "text", value = "") {
  return `<label>${label}</label><input name="${name}" type="${type}" value="${h(value)}">`;
}
function select(name, label, options, value = "") {
  return `<label>${label}</label><select name="${name}">${options.map(item => `<option ${item[0] === value ? "selected" : ""} value="${h(item[0])}">${h(item[1])}</option>`).join("")}</select>`;
}

const DEMO_ACCOUNTS = [
  ["admin.volkov", "администратор", "сотрудники, блокировки, копии"],
  ["buh.orlova", "бухгалтер", "тарифы, сроки, счета, обмен"],
  ["op.morozova", "оператор", "заявка, показание, житель"],
  ["master.lebedev", "мастер", "назначение и приёмка"],
  ["work.plumber", "сантехник", "свои заявки"],
  ["work.electric", "электрик", "свои заявки"],
  ["work.clean", "клининг", "свои заявки"],
  ["blocked.petrov", "заблокирован", "вход запрещён, причина в базе"],
];

function loginView() {
  const register = state.authMode === "register";
  const demo = `<div class="demo-accounts">
      <p class="kicker">Учебные входы</p>
      <p class="muted">Пароль всех ролей: <b>Demo2026!</b> Нажмите строку — поля заполнятся.</p>
      <table class="data">${DEMO_ACCOUNTS.map(item => `<tr>
        <td><button type="button" class="chip-fill" data-demo-login="${item[0]}">${h(item[0])}</button></td>
        <td>${h(item[1])}</td>
        <td>${h(item[2])}</td>
      </tr>`).join("")}</table>
    </div>`;
  const form = register
    ? `<form class="panel" id="register-form">
        <h1>Регистрация</h1>
        <p class="muted">Новая запись создаётся выключенной. Роль и включение задаёт администратор в разделе «Сотрудники».</p>
        ${field("full_name", "ФИО")}${field("login", "Логин")}${field("password", "Пароль", "password")}${field("phone", "Телефон")}
        <p class="error">${h(state.error)}</p>
        <button class="btn" type="submit">Зарегистрироваться</button>
        <a class="btn ghost" href="#login" style="margin-top:8px">Уже есть запись — войти</a>
      </form>`
    : `<form class="panel" id="login-form">
        <h1>Вход</h1>
        <p class="muted">Логины учебных ролей — в таблице ниже. Пароль: Demo2026!</p>
        ${field("login", "Логин")}${field("password", "Пароль", "password")}
        <p class="ok">${h(state.notice)}</p>
        <p class="error">${h(state.error)}</p>
        <button class="btn" type="submit">Войти</button>
        <a class="btn ghost" href="#register" style="margin-top:8px">Нет записи — зарегистрироваться</a>
        ${demo}
      </form>`;
  const windows = Array.from({ length: 28 }, () => "<i></i>").join("");
  return `<div class="login">
    <div class="login-hero">
      <div class="facade" aria-hidden="true">${windows}</div>
      <div class="hero-plate">
        <p class="kicker">Жилой комплекс</p>
        <div class="mark">Дом<span>ОК</span>+</div>
        <p class="addr">ул. Сосновая, д. 4 · два корпуса</p>
        <p>Учёт помещений, лицевых счетов, тарифов и заявок.</p>
        <p>Логин администратора admin.volkov, пароль Demo2026!</p>
      </div>
    </div>
    <div class="login-card">${form}</div></div>`;
}

function openModal(title, inner, onSubmit) {
  state.modal = `<div class="modal"><form class="panel" id="modal-form"><h2>${title}</h2>${inner}<p class="error" id="modal-error"></p><div class="row"><button class="btn" type="submit">Сохранить</button><button class="btn ghost" type="button" id="modal-close">Закрыть</button></div></form></div>`;
  state._submit = onSubmit;
  draw();
}

async function pageHome() {
  const [summary, debt, requests, flow, staff, tariffs] = await Promise.all([
    api("/stats/summary", {}, "/svc"),
    api("/stats/debt", {}, "/svc"),
    api("/stats/requests", {}, "/svc"),
    api("/stats/flow", {}, "/svc"),
    api("/stats/staff", {}, "/svc"),
    api("/stats/tariffs", {}, "/svc")
  ]);
  const maxDebt = Math.max(...debt.map(item => Number(item.debt)), 1);
  const bars = debt.map(item => `<div style="margin:10px 0 14px"><div class="muted">${h(item.building_name)}</div><div class="bar"><i style="width:${Math.max(4, item.debt / maxDebt * 100)}%"></i></div><div>${money(item.debt)} ₽</div></div>`).join("");
  const maxFlow = Math.max(...flow.flatMap(item => [Number(item.accrued), Number(item.paid)]), 1);
  const flowHtml = flow.map(item => `<tr><td>${fmt(item.month)}</td><td>${money(item.accrued)}</td><td>${money(item.paid)}</td><td><div class="bar"><i style="width:${item.accrued / maxFlow * 100}%"></i></div><div class="bar"><i style="width:${item.paid / maxFlow * 100}%;background:var(--gold)"></i></div></td></tr>`).join("");
  const req = requests.map(item => `<tr><td>${h(item.status)}</td><td>${item.qty}</td><td>${item.breached}</td></tr>`).join("");
  const t = staff.totals || {};
  const roleRows = (staff.by_role || []).map(item => `<tr><td>${h(roleName(item.role))}</td><td>${item.total}</td><td>${item.active_count}</td><td>${item.blocked_count}</td><td>${item.pending_count}</td></tr>`).join("");
  const periodRows = (tariffs.periods || []).map(item => `<tr><td>${fmt(item.month)}</td><td>${h(item.status)}</td><td>${fmt(item.readings_from)} — ${fmt(item.readings_to)}</td><td>${fmt(item.pay_due_date)}</td></tr>`).join("");
  return `<div class="top"><div><h1>Сводка</h1><div class="muted">Цифры считаются по базе. Декабрь 2026 открыт для расчёта.</div></div></div>
    <div class="cards">
      <div class="card">Долг по комплексу<b>${money(summary.debt)} ₽</b></div>
      <div class="card">Открытые счета<b>${summary.open_accounts}</b></div>
      <div class="card">Живые заявки<b>${summary.open_requests}</b></div>
      <div class="card">Просрочен SLA<b>${summary.sla_breached}</b></div>
    </div>
    <div class="cards">
      <div class="card">Сотрудников<b>${t.total || 0}</b></div>
      <div class="card">Активных<b>${t.active_count || 0}</b></div>
      <div class="card">Заблокированных<b>${t.blocked_count || 0}</b></div>
      <div class="card">Ждут включения<b>${t.pending_count || 0}</b></div>
    </div>
    <div class="charts">
      <div class="chart"><h2>Долг по корпусам</h2>${bars}<h2 style="margin-top:16px">Начислено и оплачено</h2><table class="data"><tr><th>Месяц</th><th>Начислено</th><th>Оплачено</th><th></th></tr>${flowHtml}</table></div>
      <div class="chart"><h2>Заявки</h2><table class="data"><tr><th>Статус</th><th>Штук</th><th>SLA</th></tr>${req}</table></div>
    </div>
    <div class="charts" style="margin-top:12px">
      <div class="chart"><h2>Сотрудники по ролям</h2><table class="data"><tr><th>Роль</th><th>Всего</th><th>Активны</th><th>Блок</th><th>Ждут</th></tr>${roleRows}</table></div>
      <div class="chart"><h2>Тарифы и сроки</h2>
        <p class="muted">Действующих ставок: ${tariffs.active_count || 0}, истекших: ${tariffs.expired_count || 0}, будущих: ${tariffs.future_count || 0}.</p>
        <table class="data"><tr><th>Месяц</th><th>Статус</th><th>Показания</th><th>Оплата до</th></tr>${periodRows}</table>
      </div>
    </div>`;
}

function table(headers, rows) {
  return `<div class="table-wrap"><table class="data"><tr>${headers.map(item => `<th>${item}</th>`).join("")}</tr>${rows.join("")}</table></div>`;
}

async function pageBuildings() {
  const q = state.settings.saved_filters.buildings || "";
  const data = await api(`/api/buildings?q=${encodeURIComponent(q)}&page_size=${state.settings.page_size}`);
  state.houses = data.rows;
  const mine = state.user.role === "dba";
  const rows = data.rows.map(item => `<tr><td>${item.building_id}</td><td>${h(item.name)}</td><td>${h(item.address)}</td>${mine ? `<td><button class="btn ghost" type="button" data-building-edit="${item.building_id}">Править</button> <button class="btn warn" type="button" data-building-delete="${item.building_id}">Удалить</button></td>` : ""}</tr>`);
  return `<div class="top"><div><h1>Корпуса</h1><div class="muted">${mine ? "Справочник домов. Создаёт, правит и удаляет администратор." : "Справочник домов. Запись ведёт администратор."}</div></div>${mine ? `<button class="btn" id="create">Новый корпус</button>` : ""}</div>
    <div class="toolbar"><input id="q" placeholder="Поиск" value="${h(q)}"></div>
    ${table(mine ? ["Код", "Название", "Адрес", ""] : ["Код", "Название", "Адрес"], rows)}`;
}

async function pagePremises() {
  const data = await api(`/api/premises?page_size=${state.settings.page_size}`);
  const mine = state.user.role === "dba";
  const rows = data.rows.map(item => `<tr><td>${h(item.building_name)}</td><td>${item.entrance_no}</td><td>${h(item.number)}</td><td>${h(item.premise_type)}</td><td>${item.area_m2}</td></tr>`);
  return `<div class="top"><div><h1>Помещения</h1><div class="muted">${mine ? "Подъезд — поле помещения. Площадь больше нуля, пара «корпус + подъезд + номер» уникальна." : "Список помещений. Новую карточку заводит администратор."}</div></div>${mine ? `<button class="btn" id="create">Новое помещение</button>` : ""}</div>${table(["Корпус", "Подъезд", "Номер", "Тип", "Площадь"], rows)}`;
}

async function pageAccounts() {
  const q = state.settings.saved_filters.accounts || "";
  const data = await api(`/api/accounts?q=${encodeURIComponent(q)}&page_size=${state.settings.page_size}`);
  const mine = state.user.role === "accountant";
  const rows = data.rows.map(item => `<tr><td>${h(item.account_number)}</td><td>${h(item.building_name)}, ${h(item.premise_number)}</td><td>${h(item.status)}</td><td>${money(item.debt)}</td></tr>`);
  return `<div class="top"><div><h1>Лицевые счета</h1><div class="muted">${mine ? "Один счёт на одно помещение. Закрытый счёт без даты закрытия база не примет." : "Связь один к одному с помещением. Новый счёт открывает бухгалтер, долг считается по операциям."}</div></div>${mine ? `<button class="btn" id="create">Новый счёт</button>` : ""}</div>
    <div class="toolbar"><input id="q" data-key="accounts" placeholder="Поиск" value="${h(q)}"></div>${table(["Счёт", "Помещение", "Статус", "Долг"], rows)}`;
}

async function pageResidents() {
  const [people, links] = await Promise.all([api("/api/residents?page_size=50"), api("/api/residence")]);
  const rows = people.rows.map(item => `<tr><td>${h(item.full_name)}</td><td>${h(item.phone || "")}</td><td>${h(item.benefit_category || "")}</td></tr>`);
  const linkRows = links.rows.map(item => `<tr><td>${h(item.full_name)}</td><td>${h(item.building_name)}, ${h(item.premise_number)}</td><td>${h(item.relation_type)}</td><td>${item.share_percent}%</td></tr>`);
  const can = state.user.role === "operator" || state.user.role === "accountant";
  return `<div class="top"><div><h1>Жители и проживание</h1><div class="muted">${can ? "Многие ко многим: житель может быть в нескольких помещениях. Телефон в базе зашифрован. Доля больше нуля и не больше 100." : "Список жителей. Карточку и долю заводят оператор и бухгалтер, телефон в базе зашифрован."}</div></div>${can ? `<div class="row"><button class="btn" id="create">Новый житель</button><button class="btn ghost" id="link-resident" type="button">Поселить</button></div>` : ""}</div>
    ${table(["Житель", "Телефон", "Льгота"], rows)}
    <h2 style="margin:18px 0 8px">Проживание</h2>
    ${table(["Житель", "Помещение", "Роль", "Доля"], linkRows)}`;
}

async function pageTariffs() {
  const data = await api("/api/tariffs");
  const rows = data.rows.map(item => `<tr><td>${h(item.service_name)}</td><td>${money(item.rate)} / ${h(item.unit)}</td><td>${h(item.premise_type || "любое")}</td><td>${fmt(item.valid_from)} — ${item.valid_to ? fmt(item.valid_to) : "открыт"}</td><td>${h(item.author_name)}</td></tr>`);
  const writer = state.user.role === "accountant";
  return `<div class="top"><div><h1>Тарифы</h1><div class="muted">${writer ? "Новая ставка — новая строка. Старую бухгалтер не затирает." : "Список ставок. Новую строку записывает только бухгалтер, администратор тариф не создаёт."}</div></div>${writer ? `<button class="btn" id="create">Новая ставка</button>` : ""}</div>${table(["Услуга", "Ставка", "Тип", "Срок", "Кто записал"], rows)}`;
}

async function pagePeriods() {
  const data = await api("/api/periods");
  const writer = state.user.role === "accountant";
  const rows = data.rows.map(item => `<tr><td>${fmt(item.month)}</td><td>${fmt(item.readings_from)} — ${fmt(item.readings_to)}</td><td>${fmt(item.pay_due_date)}</td><td>${h(item.status)}</td><td>${h(item.author_name)}</td><td>${item.status === "открыт" && writer ? `<button class="btn" data-calc="${item.period_id}">Рассчитать</button> <button class="btn ghost" data-close="${item.period_id}">Закрыть</button>` : ""}</td></tr>`);
  return `<div class="top"><div><h1>Сроки периода</h1><div class="muted">${writer ? "Окно показаний и дата оплаты. Срок «по» не может быть раньше «с»." : "Сроки месяца смотрит администратор. Указывает и закрывает их бухгалтер."}</div></div>${writer ? `<button class="btn" id="create">Новый месяц</button>` : ""}</div>${table(["Месяц", "Показания", "Оплата", "Статус", "Кто указал", ""], rows)}`;
}

async function pageEntries() {
  const data = await api(`/api/entries?page_size=${state.settings.page_size}`);
  const rows = data.rows.map(item => `<tr><td>${h(item.account_number)}</td><td>${fmt(item.month)}</td><td>${h(item.entry_kind)}</td><td>${h(item.service_name || item.purpose || "")}</td><td>${item.amount != null ? money(item.amount) : h(item.reading_value)}</td><td>${item.is_estimated ? "норматив" : ""} ${item.needs_check ? "проверить" : ""}</td></tr>`);
  const buttons = [];
  if (state.user.role === "operator" || state.user.role === "accountant") buttons.push(`<button class="btn" id="reading">Показание</button>`);
  if (state.user.role === "accountant") buttons.push(`<button class="btn" id="payment">Оплата</button>`);
  const who = { operator: "Показание может записать оператор. Оплату проводит бухгалтер.", accountant: "Показание и оплату проводит бухгалтер. Закрытый месяц обычная роль не переписывает.", dba: "Список операций. Показание пишет оператор или бухгалтер, оплату — бухгалтер. Аварийную сумму администратор меняет у себя, в карточке сотрудников, и только с номером протокола." }[state.user.role] || "Список операций.";
  return `<div class="top"><div><h1>Операции</h1><div class="muted">${who}</div></div><div class="row">${buttons.join("")}</div></div>${table(["Счёт", "Месяц", "Вид", "Основание", "Сумма / показание", "Метка"], rows)}`;
}

async function pageRequests() {
  const data = await api("/api/requests?page_size=50");
  const rows = data.rows.map(item => `<tr>
    <td>${item.request_id}</td><td>${h(item.building_name)}, ${h(item.premise_number)}</td>
    <td>${h(item.work_type)}<br><span class="tag ${item.sla_breached ? "bad" : ""}">${h(item.status)}</span></td>
    <td>${h(item.description)}${item.resolution ? `<div class="muted">${h(item.resolution)}</div>` : ""}</td>
    <td>${h(item.assignee_name || "не назначен")}</td>
    <td>${requestActions(item)}</td></tr>`);
  const hint = { operator: "Оператор принимает заявку. Назначает мастер, работу ведёт назначенный работник, принимает мастер.", master: "Мастер назначает работника того же вида работ и принимает заявку только после DONE.", worker: "Видны только свои заявки. Чужую работу взять нельзя.", dba: "Очередь заявок. Принимает оператор, назначает мастер, закрывает мастер. Администратор заявки не переназначает." }[state.user.role] || "Заявки.";
  return `<div class="top"><div><h1>Заявки</h1><div class="muted">${hint}</div></div>${state.user.role === "operator" ? `<button class="btn" id="create">Новая заявка</button>` : ""}</div>${table(["№", "Помещение", "Статус", "Текст", "Исполнитель", ""], rows)}`;
}
function requestActions(item) {
  if (state.user.role === "master" && !["DONE", "CLOSED"].includes(item.status)) return `<button class="btn" data-assign="${item.request_id}" data-work="${h(item.work_type)}">Назначить</button>`;
  if (state.user.role === "master" && item.status === "DONE") return `<button class="btn" data-accept="${item.request_id}">Принять</button>`;
  if (state.user.role === "worker" && item.assignee_id === state.user.user_id) {
    if (["REDIRECTED", "ON_HOLD"].includes(item.status)) return `<button class="btn" data-status="IN_WORK" data-id="${item.request_id}">В работу</button>`;
    if (item.status === "IN_WORK") return `<button class="btn" data-status="DONE" data-id="${item.request_id}">Сделано</button> <button class="btn ghost" data-status="ON_HOLD" data-id="${item.request_id}">Пауза</button>`;
  }
  return "";
}

function staffStatus(item) {
  if (item.is_blocked) {
    const when = item.blocked_at ? fmt(String(item.blocked_at).slice(0, 10)) : "";
    return `<span class="tag bad">заблокирован</span><div class="muted">${h(item.block_reason || "")}${when ? " · " + when : ""}</div>`;
  }
  if (!item.is_active) return `<span class="tag bad">ждёт включения</span>`;
  return "активен";
}

async function pageUsers() {
  const [data, staff] = await Promise.all([api("/api/users"), api("/stats/staff", {}, "/svc")]);
  state.staff = data.rows;
  const q = (state.settings.saved_filters.users || "").toLowerCase();
  const rows = data.rows.filter(item => !q || `${item.login} ${item.full_name} ${item.role}`.toLowerCase().includes(q)).map(item => `<tr>
    <td>${h(item.login)}</td><td>${h(item.full_name)}</td><td>${roleName(item.role)}</td><td>${h(item.work_type || "—")}</td>
    <td>${staffStatus(item)}</td>
    <td><button class="btn ghost" type="button" data-user-edit="${item.user_id}">Править</button>
      ${item.is_blocked
        ? `<button class="btn" type="button" data-user-unblock="${item.user_id}">Разблокировать</button>`
        : `<button class="btn warn" type="button" data-user-block="${item.user_id}">Блокировать</button>`}
    </td></tr>`);
  const t = staff.totals || {};
  return `<div class="top"><div><h1>Администрирование</h1><div class="muted">Сотрудники, роли, блокировка с причиной. Тарифы администратор не записывает: их ведёт бухгалтер.</div></div><button class="btn" id="create">Новый сотрудник</button></div>
    <div class="cards">
      <div class="card">Всего записей<b>${t.total || data.rows.length}</b></div>
      <div class="card">Активных<b>${t.active_count || 0}</b></div>
      <div class="card">Заблокированных<b>${t.blocked_count || 0}</b></div>
      <div class="card">Ждут включения<b>${t.pending_count || 0}</b></div>
    </div>
    <div class="toolbar"><input id="q" data-key="users" placeholder="Поиск сотрудника" value="${h(state.settings.saved_filters.users || "")}"></div>
    ${table(["Логин", "ФИО", "Роль", "Вид работ", "Состояние", ""], rows)}
    <div class="panel" style="margin-top:16px">
      <h2>Проверка прав в базе</h2>
      <p class="muted">Команда SET ROLE role_operator и попытка записать тариф. База должна отказать.</p>
      <button class="btn ghost" type="button" id="role-check">Проверить запрет</button>
      <p id="role-result" class="muted"></p>
    </div>
    <form class="panel" id="adjust-form" style="margin-top:16px">
      <h2>Аварийная правка закрытого периода</h2>
      <p class="muted">Меняет сумму начисления или оплаты. Без номера протокола триггер базы запись не пропустит.</p>
      ${field("entry_id", "Код операции", "number")}${field("amount", "Новая сумма", "number")}${field("protocol", "Номер протокола")}
      <p class="error" id="adjust-error"></p>
      <button class="btn" type="submit">Записать в базу</button>
    </form>`;
}

async function pageAudit() {
  const data = await api("/api/audit?page_size=30");
  const rows = data.rows.map(item => `<tr><td>${h(String(item.at).replace("T", " ").slice(0, 19))}</td><td>${h(item.login || "")}</td><td>${h(item.table_name)}</td><td>${h(item.action)}</td><td>${h(item.row_pk || "")}</td></tr>`);
  return `<div class="top"><div><h1>Журнал</h1><div class="muted">Сервер сам пишет, кто что изменил. Администратор журнал только смотрит.</div></div></div>${table(["Когда", "Кто", "Таблица", "Действие", "Строка"], rows)}`;
}

function pageExchange() {
  const writer = state.user.role === "accountant";
  const form = writer
    ? `<form id="import-form" style="margin-top:16px"><label>Файл оплат CSV</label><input type="file" name="file" accept=".csv,text/csv" required><div class="row" style="margin-top:8px"><button class="btn ghost" type="submit" data-mode="preview">Разобрать</button><button class="btn" type="submit" data-mode="commit">Записать</button></div></form><pre id="import-result"></pre>`
    : `<p class="muted">Файл оплат записывает бухгалтер. Здесь можно только скачать выгрузку.</p>`;
  return `<div class="top"><div><h1>Обмен</h1><div class="muted">CSV долга, тарифов и заявок. SQL — только тарифы. Импорт оплат целиком пишется или целиком отменяется.</div></div></div>
    <div class="panel" style="width:100%;max-width:760px">
      <div class="row"><a class="btn" href="/api/export/csv?entity=debt">CSV долга</a><a class="btn ghost" href="/api/export/csv?entity=tariffs">CSV тарифов</a><a class="btn ghost" href="/api/export/sql?entity=tariffs">SQL тарифов</a></div>
      ${form}
    </div>`;
}

async function pageBackup() {
  const files = await api("/admin/backups", {}, "/svc");
  const log = await api("/admin/log", {}, "/svc");
  const rows = files.map(item => `<tr><td>${h(item.file)}</td><td>${item.bytes}</td><td><button class="btn warn" data-restore="${h(item.file)}">Восстановить</button></td></tr>`).join("");
  return `<div class="top"><div><h1>Резервные копии</h1><div class="muted">Отдельный сервис: копия, журнал и восстановление. Это не раздел тарифов.</div></div><button class="btn" id="make-backup">Снять копию</button></div>
    ${table(["Файл", "Байт", ""], rows ? [rows] : ["<tr><td colspan=3>Копий ещё нет</td></tr>"])}
    <h2 style="margin:16px 0 8px">Журнал копий</h2><pre class="panel">${h(log.text || "")}</pre>`;
}

function pageSettings() {
  const s = state.settings;
  return `<div class="top"><div><h1>Настройки</h1><div class="muted">Хранятся на сервере, а не только в браузере.</div></div></div>
    <form class="panel" id="settings-form" style="max-width:420px">
      ${select("theme", "Тема", [["light", "светлая"], ["dark", "тёмная"]], s.theme)}
      ${select("date_format", "Дата", [["DD.MM.YYYY", "ДД.ММ.ГГГГ"], ["YYYY-MM-DD", "ГГГГ-ММ-ДД"]], s.date_format)}
      ${field("page_size", "Строк на странице", "number", s.page_size)}
      <p class="error"></p><button class="btn" type="submit">Сохранить</button>
    </form>
    <div class="help panel" style="margin-top:12px"><h2>Клавиши</h2>
      <p><kbd>Alt</kbd>+<kbd>H</kbd> сводка, <kbd>Alt</kbd>+<kbd>Z</kbd> заявки, <kbd>Alt</kbd>+<kbd>T</kbd> тарифы, <kbd>Alt</kbd>+<kbd>O</kbd> операции, <kbd>Alt</kbd>+<kbd>E</kbd> обмен, <kbd>Alt</kbd>+<kbd>B</kbd> копии, <kbd>Alt</kbd>+<kbd>N</kbd> создать, <kbd>Alt</kbd>+<kbd>F</kbd> поиск, <kbd>Alt</kbd>+<kbd>S</kbd> сохранить, <kbd>Esc</kbd> закрыть.</p>
    </div>`;
}

const PAGES = { home: pageHome, buildings: pageBuildings, premises: pagePremises, accounts: pageAccounts, residents: pageResidents, tariffs: pageTariffs, periods: pagePeriods, entries: pageEntries, requests: pageRequests, users: pageUsers, audit: pageAudit, exchange: pageExchange, backup: pageBackup, settings: pageSettings };

let drawSeq = 0;
function draw() {
  const seq = ++drawSeq;
  document.body.dataset.theme = state.settings.theme || "light";
  const root = document.getElementById("app");
  if (!state.user) { root.innerHTML = loginView(); return; }
  root.innerHTML = shell(`<p class="muted">Загрузка…</p>`);
  Promise.resolve(PAGES[state.route]()).then(html => {
    if (seq !== drawSeq) return;
    root.innerHTML = shell(html);
  }).catch(error => {
    if (seq !== drawSeq) return;
    root.innerHTML = shell(`<p class="error">${h(error.message)}</p>`);
  });
}

async function doLogin(login, password) {
  try {
    const data = await api("/api/login", { method: "POST", body: { login, password } });
    state.token = data.token;
    state.user = data.user;
    state.settings = { ...state.settings, ...(data.settings || {}) };
    localStorage.setItem("domok_token", state.token);
    state.error = "";
    state.notice = "";
    state.route = data.user.role === "dba" ? "users" : "home";
    draw();
  } catch (error) {
    state.error = error.message;
    state.user = null;
    draw();
  }
}

function formData(form) { return Object.fromEntries(new FormData(form).entries()); }

function clicked(event) {
  const node = event.target instanceof Element ? event.target : event.target.parentElement;
  return node;
}

document.addEventListener("click", async event => {
  const node = clicked(event);
  if (!node) return;
  const go = node.closest("a[href^='#']");
  if (go && go.getAttribute("href").length > 1) {
    event.preventDefault();
    const route = go.getAttribute("href").slice(1);
    if (route === "login" || route === "register") {
      state.authMode = route === "register" ? "register" : "login";
      state.error = "";
      state.notice = state.authMode === "login" ? state.notice : "";
      history.replaceState(null, "", "#" + route);
      draw();
      return;
    }
    state.route = route;
    if (!PAGES[state.route]) return;
    state.pageError = "";
    history.replaceState(null, "", "#" + state.route);
    draw();
    return;
  }
  if (node.closest("#logout")) {
    state.token = ""; state.user = null; state.modal = null;
    localStorage.removeItem("domok_token"); draw(); return;
  }
  if (node.closest("#modal-close")) { state.modal = null; draw(); return; }
  if (node.closest("#create")) { creators[state.route]?.(); return; }
  if (node.closest("#link-resident")) { linkForm(); return; }
  const buildingEdit = node.closest("[data-building-edit]");
  if (buildingEdit) {
    const item = state.houses.find(row => String(row.building_id) === buildingEdit.dataset.buildingEdit);
    if (!item) return;
    openModal("Корпус", field("name", "Название", "text", item.name) + field("address", "Адрес", "text", item.address), body => api(`/api/buildings/${item.building_id}`, { method: "PUT", body }));
    return;
  }
  const buildingDelete = node.closest("[data-building-delete]");
  if (buildingDelete) {
    if (!confirm("Удалить корпус? Если в нём есть помещения, база откажет.")) return;
    try {
      await api(`/api/buildings/${buildingDelete.dataset.buildingDelete}`, { method: "DELETE" });
      state.pageError = "";
      draw();
    } catch (error) {
      state.pageError = error.message;
      draw();
    }
    return;
  }
  if (node.closest("#reading")) { readingForm(); return; }
  if (node.closest("#payment")) { paymentForm(); return; }
  const calc = node.closest("[data-calc]");
  if (calc) { await api(`/api/periods/${calc.dataset.calc}/calculate`, { method: "POST" }); draw(); return; }
  const close = node.closest("[data-close]");
  if (close) { await api(`/api/periods/${close.dataset.close}/close`, { method: "POST" }); draw(); return; }
  const assign = node.closest("[data-assign]");
  if (assign) { assignForm(assign.dataset.assign, assign.dataset.work); return; }
  const accept = node.closest("[data-accept]");
  if (accept) { await api(`/api/requests/${accept.dataset.accept}/close`, { method: "POST" }); draw(); return; }
  const status = node.closest("[data-status]");
  if (status) { statusForm(status.dataset.id, status.dataset.status); return; }
  const fill = node.closest("[data-demo-login]");
  if (fill) {
    const form = document.getElementById("login-form");
    if (form) {
      form.login.value = fill.dataset.demoLogin;
      form.password.value = "Demo2026!";
    }
    return;
  }
  const editUser = node.closest("[data-user-edit]");
  if (editUser) {
    const item = state.staff.find(row => String(row.user_id) === editUser.dataset.userEdit);
    if (!item) return;
    openModal("Запись сотрудника", field("login", "Логин", "text", item.login) + field("password", "Новый пароль", "password") + field("full_name", "ФИО", "text", item.full_name) + field("phone", "Телефон", "text", item.phone || "") + select("role", "Роль", [["operator", "оператор"], ["master", "мастер"], ["worker", "работник"], ["accountant", "бухгалтер"], ["dba", "администратор"]], item.role) + select("work_type", "Вид работ", [["", "нет"], ["сантехника", "сантехника"], ["электрика", "электрика"], ["клининг", "клининг"], ["лифт", "лифт"]], item.work_type || "") + select("is_active", "Состояние", [["true", "включена"], ["false", "выключена"]], item.is_active ? "true" : "false"), body => {
      body.is_active = body.is_active === "true";
      body.work_type = body.work_type || null;
      return api(`/api/users/${item.user_id}`, { method: "PUT", body });
    });
    return;
  }
  const blockUser = node.closest("[data-user-block]");
  if (blockUser) {
    openModal("Блокировка сотрудника", `<p class="muted">Причина обязательна и сохранится в базе.</p><label>Причина</label><textarea name="reason" required></textarea>`, body => {
      if (!body.reason || body.reason.trim().length < 5) throw new Error("укажите причину блокировки не короче 5 символов");
      return api(`/api/users/${blockUser.dataset.userBlock}/block`, { method: "POST", body: { reason: body.reason.trim() } });
    });
    return;
  }
  const unblockUser = node.closest("[data-user-unblock]");
  if (unblockUser) {
    if (!confirm("Разблокировать сотрудника? После этого он снова сможет войти.")) return;
    try {
      await api(`/api/users/${unblockUser.dataset.userUnblock}/unblock`, { method: "POST" });
      draw();
    } catch (error) {
      state.pageError = error.message;
      draw();
    }
    return;
  }
  if (node.closest("#role-check")) {
    const data = await api("/api/admin/role-check", { method: "POST" });
    const box = document.getElementById("role-result");
    if (box) box.textContent = data.message;
    return;
  }
  if (node.closest("#make-backup")) { await api("/admin/backup", { method: "POST" }, "/svc"); draw(); return; }
  const download = node.closest("a.btn");
  if (download && download.getAttribute("href")?.includes("/api/")) {
    event.preventDefault();
    const response = await fetch(download.getAttribute("href"), { headers: { Authorization: "Bearer " + state.token } });
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = download.textContent.trim() + ".txt";
    link.click();
    return;
  }
  const restore = node.closest("[data-restore]");
  if (restore) {
    if (!confirm("Восстановить базу из этой копии?")) return;
    await api("/admin/restore", { method: "POST", body: { file: restore.dataset.restore } }, "/svc");
    draw();
  }
});

document.addEventListener("change", event => {
  if (event.target.id !== "q") return;
  state.settings.saved_filters[event.target.dataset.key || state.route] = event.target.value;
  draw();
});

document.addEventListener("submit", async event => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  if (form.id === "login-form") {
    event.preventDefault();
    const body = formData(form);
    doLogin(body.login, body.password);
    return;
  }
  if (form.id === "register-form") {
    event.preventDefault();
    try {
      const data = await api("/api/register", { method: "POST", body: formData(form) });
      state.authMode = "login";
      state.error = "";
      state.notice = data.message;
      draw();
    } catch (error) {
      state.error = error.message;
      draw();
    }
    return;
  }
  if (form.id === "adjust-form") {
    event.preventDefault();
    const body = formData(form);
    body.entry_id = Number(body.entry_id);
    body.amount = Number(body.amount);
    try {
      await api("/api/admin/adjust", { method: "POST", body });
      const box = document.getElementById("adjust-error");
      if (box) { box.className = "ok"; box.textContent = "Сумма записана, строка попала в журнал."; }
    } catch (error) {
      const box = document.getElementById("adjust-error");
      if (box) { box.className = "error"; box.textContent = error.message; }
    }
    return;
  }
  if (form.id === "modal-form") {
    event.preventDefault();
    try { await state._submit(formData(form)); state.modal = null; draw(); }
    catch (error) { const box = document.getElementById("modal-error"); if (box) box.textContent = error.message; }
    return;
  }
  if (form.id === "settings-form") {
    event.preventDefault();
    const body = formData(form);
    body.page_size = Number(body.page_size);
    body.saved_filters = state.settings.saved_filters || {};
    try {
      await api("/api/me/settings", { method: "PUT", body });
      state.settings = { ...state.settings, ...body };
      draw();
    } catch (error) {
      const box = form.querySelector(".error");
      if (box) box.textContent = error.message;
    }
    return;
  }
  if (form.id === "import-form") {
    event.preventDefault();
    const mode = event.submitter?.dataset.mode || "preview";
    const result = await api(`/api/import/${mode}`, { method: "POST", body: new FormData(form) });
    const box = document.getElementById("import-result");
    if (box) box.textContent = JSON.stringify(result, null, 2);
  }
});

const creators = {
  buildings() {
    openModal("Корпус", field("name", "Название") + field("address", "Адрес"), body => api("/api/buildings", { method: "POST", body }));
  },
  async premises() {
    const data = await api("/api/buildings?page_size=50");
    openModal("Помещение", select("building_id", "Корпус", data.rows.map(item => [String(item.building_id), item.name])) + field("entrance_no", "Подъезд", "number", "1") + field("number", "Номер") + select("premise_type", "Тип", [["жилое", "жилое"], ["нежилое", "нежилое"]]) + field("area_m2", "Площадь, м2", "number"), body => {
      body.building_id = Number(body.building_id);
      body.entrance_no = Number(body.entrance_no);
      body.area_m2 = Number(body.area_m2);
      return api("/api/premises", { method: "POST", body });
    });
  },
  async accounts() {
    const [premises, accounts] = await Promise.all([api("/api/premises?page_size=50"), api("/api/accounts?page_size=50")]);
    const taken = new Set(accounts.rows.map(item => item.premise_id));
    const free = premises.rows.filter(item => !taken.has(item.premise_id));
    if (!free.length) {
      state.pageError = "Свободных помещений нет: у каждого уже есть лицевой счёт.";
      draw();
      return;
    }
    openModal("Лицевой счёт", select("premise_id", "Помещение", free.map(item => [String(item.premise_id), `${item.building_name}, ${item.number}`])) + field("account_number", "Номер счёта") + select("status", "Статус", [["открыт", "открыт"], ["закрыт", "закрыт"]]) + field("opened_on", "Открыт", "date", "2026-12-01") + field("closed_on", "Закрыт", "date"), body => {
      body.premise_id = Number(body.premise_id);
      body.closed_on = body.closed_on || null;
      return api("/api/accounts", { method: "POST", body });
    });
  },
  residents() {
    openModal("Житель", field("full_name", "ФИО") + field("phone", "Телефон") + field("benefit_category", "Льгота"), body => api("/api/residents", { method: "POST", body }));
  },
  tariffs() {
    openModal("Новая ставка", field("service_name", "Услуга", "text", "Содержание жилья") + field("unit", "Единица", "text", "м2") + field("rate", "Ставка", "number") + field("norm_value", "Норматив", "number") + select("premise_type", "Тип помещения", [["жилое", "жилое"], ["нежилое", "нежилое"]]) + field("valid_from", "Действует с", "date") + field("valid_to", "Действует по", "date"), body => {
      body.rate = Number(body.rate); body.norm_value = body.norm_value ? Number(body.norm_value) : null; body.valid_to = body.valid_to || null;
      return api("/api/tariffs", { method: "POST", body });
    });
  },
  periods() {
    openModal("Сроки месяца", field("month", "Любой день месяца", "date") + field("readings_from", "Показания с", "date") + field("readings_to", "Показания по", "date") + field("pay_due_date", "Оплатить до", "date"), body => api("/api/periods", { method: "POST", body }));
  },
  requests() {
    openModal("Заявка", field("premise_id", "Код помещения", "number", "1") + select("work_type", "Вид работ", [["сантехника", "сантехника"], ["электрика", "электрика"], ["клининг", "клининг"], ["лифт", "лифт"]]) + field("category", "Категория", "text", "сантехника") + select("priority", "Приоритет", [["низкий", "низкий"], ["обычный", "обычный"], ["высокий", "высокий"], ["аварийный", "аварийный"]], "обычный") + `<label>Описание</label><textarea name="description"></textarea>`, body => { body.premise_id = Number(body.premise_id); return api("/api/requests", { method: "POST", body }); });
  },
  users() {
    openModal("Сотрудник", field("login", "Логин") + field("password", "Пароль") + field("full_name", "ФИО") + select("role", "Роль", [["operator", "оператор"], ["master", "мастер"], ["worker", "работник"], ["accountant", "бухгалтер"], ["dba", "администратор"]]) + select("work_type", "Вид работ", [["", "нет"], ["сантехника", "сантехника"], ["электрика", "электрика"], ["клининг", "клининг"], ["лифт", "лифт"]]), body => { body.is_active = true; return api("/api/users", { method: "POST", body }); });
  }
};

async function linkForm() {
  const [people, premises] = await Promise.all([api("/api/residents?page_size=50"), api("/api/premises?page_size=50")]);
  openModal("Проживание", select("resident_id", "Житель", people.rows.map(item => [String(item.resident_id), item.full_name])) + select("premise_id", "Помещение", premises.rows.map(item => [String(item.premise_id), `${item.building_name}, ${item.number}`])) + select("relation_type", "Роль", [["собственник", "собственник"], ["проживающий", "проживающий"]]) + field("share_percent", "Доля, %", "number", "100") + field("valid_from", "С даты", "date", "2026-01-01"), body => {
    body.resident_id = Number(body.resident_id);
    body.premise_id = Number(body.premise_id);
    body.share_percent = Number(body.share_percent);
    body.valid_to = null;
    return api("/api/residence", { method: "POST", body });
  });
}
async function readingForm() {
  const [accounts, tariffs] = await Promise.all([api("/api/accounts?page_size=50"), api("/api/tariffs")]);
  const acc = accounts.rows.map(item => [String(item.account_id), item.account_number]);
  const tar = tariffs.rows.filter(item => item.unit !== "м2").map(item => [String(item.tariff_id), item.service_name + " " + item.rate]);
  openModal("Показание", select("account_id", "Счёт", acc) + select("tariff_id", "Услуга", tar) + field("reading_date", "Дата", "date", "2026-12-01") + field("meter_number", "Номер прибора") + field("reading_value", "Значение", "number"), body => {
    body.account_id = Number(body.account_id); body.tariff_id = Number(body.tariff_id); body.reading_value = Number(body.reading_value);
    return api("/api/readings", { method: "POST", body });
  });
}
async function paymentForm() {
  const [accounts, periods] = await Promise.all([api("/api/accounts?page_size=50"), api("/api/periods")]);
  openModal("Оплата", select("account_id", "Счёт", accounts.rows.map(item => [String(item.account_id), item.account_number])) + select("period_id", "Период", periods.rows.filter(item => item.status === "открыт").map(item => [String(item.period_id), item.month])) + field("amount", "Сумма", "number") + field("purpose", "Назначение"), body => {
    body.account_id = Number(body.account_id); body.period_id = Number(body.period_id); body.amount = Number(body.amount);
    return api("/api/payments", { method: "POST", body });
  });
}
async function assignForm(id, work) {
  const data = await api(`/api/workers?work_type=${encodeURIComponent(work)}`);
  openModal("Назначение", select("worker_id", "Работник", data.rows.map(item => [String(item.user_id), item.full_name])), body => api(`/api/requests/${id}/assign`, { method: "POST", body: { worker_id: Number(body.worker_id) } }));
}
function statusForm(id, status) {
  const extra = status === "DONE" ? `<label>Что сделано</label><textarea name="resolution"></textarea>` : "";
  openModal("Статус " + status, extra || "<p>Подтвердите переход.</p>", body => api(`/api/requests/${id}/status`, { method: "POST", body: { status, resolution: body.resolution || null } }));
}

document.addEventListener("keydown", event => {
  if (!state.user) return;
  if (event.key === "Escape") { state.modal = null; draw(); }
  if (!event.altKey) return;
  const go = { h: "home", z: "requests", t: "tariffs", o: "entries", e: "exchange", b: "backup", f: "search", n: "new", s: "save" }[event.key.toLowerCase()];
  if (!go) return;
  event.preventDefault();
  if (go === "search") { document.getElementById("q")?.focus(); return; }
  if (go === "new") { document.getElementById("create")?.click(); return; }
  if (go === "save") { document.querySelector("#modal-form button.btn, #settings-form button.btn")?.click(); return; }
  if (allowed(NAV.find(item => item[0] === go)[2])) { state.route = go; draw(); }
});

window.addEventListener("hashchange", () => {
  const route = location.hash.slice(1);
  if (route === "login" || route === "register") {
    if (state.user) return;
    state.authMode = route === "register" ? "register" : "login";
    state.error = "";
    draw();
    return;
  }
  if (!PAGES[route] || route === state.route) return;
  state.route = route;
  draw();
});

async function boot() {
  if (location.hash === "#register") state.authMode = "register";
  const route = location.hash.slice(1);
  if (PAGES[route]) state.route = route;
  if (!state.token) { draw(); return; }
  try {
    const data = await api("/api/me");
    state.user = data.user; state.settings = { ...state.settings, ...data.settings }; draw();
  } catch { state.token = ""; draw(); }
}
boot();
