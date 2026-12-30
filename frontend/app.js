const shop = location.pathname.split('/')[1]
const saved = k => {
    try {
        const a = JSON.parse(localStorage.getItem(shop + ':' + k));
        return Array.isArray(a) ? [...new Set(a.filter(i => Number.isSafeInteger(i) && i >= 0 && i < 1e9))].slice(0, k === 'cart' ? 10 : 100) : []
    } catch {
        return []
    }
}

function persist() {
    for (const [k, v] of Object.entries({
            cart,
            fav
        })) localStorage.setItem(shop + ':' + k, JSON.stringify(v))
}
let generation = 0

const $ = s => document.querySelector(s),
    main = $('main'),
    d = $('dialog'),
    names = ['Каталог', 'Избранное', 'Корзина', 'Заявки'],
    cats = ['Все', 'Обувь', 'Одежда', 'Сумки'],
    price = n => n.toLocaleString('ru') + ' ₽',
    sum = a => price(a.reduce((n, i) => n + p[i][3], 0))
let page = 0,
    cat = 0,
    q = '',
    orders = [],
    busy = [],
    fav = saved('fav'),
    cart = saved('cart')

function toggle(a, i) {
    if (!a.includes(i) && a.length >= (a === cart ? 10 : 100)) {
        $('#msg').textContent = 'Лимит списка достигнут';
        return
    }
    a.includes(i) ? a.splice(a.indexOf(i), 1) : a.push(i);
    persist();
    go(page, offset, historyOffset)
}
let p = [],
    ids = [],
    desc = {},
    availability = {},
    seller = false,
    customer = 0
async function api(action, data) {
    const response = await fetch('/' + shop + '/' + action, data ? {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify(data)
    } : {})
    const result = await response.json()
    if (!response.ok) throw Error(result.error || 'Ошибка сервера')
    return result
}

const escapeText = value => String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", "&#39;")
let sizes = [],
    total = 0,
    offset = 0,
    historyOffset = 0,
    moreOrders = false,
    delay
const chunk = 4

function pagination(start, count, step, handler) {
    if (count <= step && !start) return ''
    return `<div class="line pager"><button onclick="${handler}(${start-step})" ${start?'':'disabled'}>← Назад</button><small>Стр. ${start/step+1}</small><button onclick="${handler}(${start+step})" ${start+step<count?'':'disabled'}>Далее →</button></div>`
}

function catalogAt(start) {
    go(page, start, historyOffset)
}

function historyAt(start) {
    go(3, offset, start)
}

function refreshFilters() {
    clearTimeout(delay)
    generation++
    delay = setTimeout(() => go(0, 0, 0, true), 180)
}
async function go(n, start = 0, hist = 0, onlyGrid = false) {
    clearTimeout(delay)
    const current = ++generation
    $('#msg').textContent = ''
    try {
        const params = new URLSearchParams({
            limit: chunk,
            offset: start,
            history: hist,
            page: n === 3 ? 'orders' : 'browse',
            sort: 3
        })
        if (n === 0) {
            Object.entries({
                q,
                category: cat,
                low: low || 0,
                high: high || 100000000,
                size,
                available,
                sort: sort || 3
            }).forEach(([k, v]) => params.set(k, v))
        }
        if (n === 1 || n === 2) {
            params.set('kind', 'ids')
            params.set('include', (n === 1 ? fav : cart).join(','))
            if (n === 2) params.set('limit', 10)
        }
        const state = await api('state?' + params)
        if (current !== generation) return
        if (start >= state.total && start > 0) return go(n, 0, hist)
        offset = start;
        historyOffset = hist;
        moreOrders = state.moreOrders
        total = state.total;
        sizes = state.sizes.map(escapeText)
        $('header strong').textContent = state.name
        document.documentElement.style.setProperty('--accent', state.accent)
        document.documentElement.style.setProperty('--ink', shop === 'archive' ? '#111' : 'white')
        p = [];
        desc = {}
        for (const item of [...state.products, ...state.linked]) {
            p[item.id] = [escapeText(item.name), item.category, escapeText(item.size), item.price]
            desc[item.id] = item.description
        }
        ids = state.products.map(x => x.id)
        if (n === 2) cart = cart.filter(i => p[i])
        orders = state.orders;
        availability = state.busy;
        busy = Object.keys(availability).map(Number)
        seller = state.seller;
        customer = state.buyer
        $('header button').textContent = seller ? 'Управление ↗' : 'Продавец ↗'
        page = n
        if (onlyGrid && $('.grid')) grid()
        else draw()
    } catch (e) {
        if (current === generation) $('#msg').textContent = e.message
    }
}
async function journal(before = '') {
    try {
        const rows = await api('audit' + (before ? '?before=' + before : ''))
        if (!d.open) d.showModal()
        const labels = {
            created: 'Заявка',
            expired: 'Резерв истёк',
            edited: 'Товар изменён',
            status: 'Статус заказа',
            login: 'Вход',
            logout: 'Выход'
        }
        d.innerHTML = '<div class=line><h2>Журнал</h2><button onclick="d.close()">✕</button></div>'
        for (const row of rows) {
            const entry = document.createElement('p')
            entry.className = 'row'
            entry.textContent = [new Date(row.created * 1000).toLocaleString('ru'), row.actor, labels[row.event] || row.event, row.ref === null ? '' : '№' + row.ref, row.details].filter(Boolean).join(' · ')
            d.append(entry)
        }
        if (rows.length === 50) d.insertAdjacentHTML('beforeend', `<button onclick="journal(${rows.at(-1).id})">Ранее</button>`)
        d.scrollTop = 0
    } catch (e) {
        $('#msg').textContent = e.message
    }
}

function login() {
    if (seller) return go(3)
    d.innerHTML = '<h2>Вход продавца</h2><p>Код запуска находится в папке проекта в .private/' + shop + '-owner.txt или .private/' + shop + '-manager.txt</p><input type=password placeholder="Код продавца"><p id=err></p><button onclick="d.close()">Закрыть</button> <button class=on onclick="authenticate()">Войти</button>'
    d.showModal()
}
async function authenticate() {
    try {
        await api('login', {
            key: $('dialog input').value.trim()
        });
        d.close();
        d.replaceChildren();
        await go(3)
    } catch (e) {
        $('#err').textContent = e.message
    }
}
async function logout() {
    await api('logout', {});
    await go(0)
}

function editor(i) {
    d.innerHTML = `<div class=line><h2>${p[i][0]}</h2><button onclick="d.close()">✕</button></div>
 <label>Цена, ₽<input id=cost type=number min=1 value="${p[i][3]}"></label><label>Описание вещи<textarea maxlength=1200 rows=7 placeholder="Состояние, замеры, материал, дефекты…"></textarea></label>
 <small id=notice></small><button class=buy onclick="saveText(${i},this)">Сохранить</button>`
    const t = $('textarea')
    t.value = description(i)
    t.oninput = () => $('#notice').textContent = t.value.length + ' / 1200'
    t.oninput()
    d.showModal()
}
async function saveText(product, button) {
    button.disabled = true
    const body = $('textarea').value.trim()
    try {
        await api('edit', {
            id: product,
            description: body,
            price: Number($('#cost').value)
        })
        d.close()
        await go(3, offset, historyOffset)
        $('#msg').textContent = 'Описание сохранено · ' + p[product][0]
    } catch {
        button.disabled = false;
        $('#notice').textContent = 'Не удалось сохранить. Повтори попытку.'
    }
}
let low = '',
    high = '',
    size = '',
    available = false,
    sort = 0
const description = i => desc[i] || ''

function resetFilters() {
    low = high = size = q = '';
    available = false;
    sort = cat = 0;
    go(0)
}

function filters() {
    return `<section class=filters>
 <label>От, ₽<input type=number min=0 placeholder="0" oninput="low=this.value;refreshFilters()"></label>
 <label>До, ₽<input type=number min=0 placeholder="Без лимита" oninput="high=this.value;refreshFilters()"></label>
 <label>Размер<select onchange="size=this.value;refreshFilters()"><option value="">Все</option>${sizes.map(x=>`<option ${x===size?'selected':''}>${x}</option>`).join('')}</select></label>
 </section><div class="line tools"><label><input type=checkbox ${available?'checked':''} onchange="available=this.checked;refreshFilters()"> В наличии</label>
 <select aria-label="Сортировка" onchange="sort=this.selectedIndex;refreshFilters()">${['По умолчанию','Сначала дешевле','Сначала дороже'].map((x,i)=>`<option ${i===sort?'selected':''}>${x}</option>`).join('')}</select></div>
 <div class=line><small id=count></small><button class=clear onclick="resetFilters()">Сбросить фильтры</button></div>`
}

function grid() {
    const a = ids
    if (!page) $('#count').textContent = high && +low > +high ? 'Проверь диапазон цен' : 'Найдено: ' + total
    $('#paging').innerHTML = pagination(offset, total, chunk, 'catalogAt')
    $('.grid').innerHTML = a.map(i => `<article onclick="detail(${i})"><img src="${i}.jpg" alt="${p[i][0]}"><button aria-label="Избранное" onclick="event.stopPropagation();toggle(fav,${i})">${fav.includes(i)?'♥':'♡'}</button><small>${busy.includes(i)?availability[i]:p[i][2]}</small><b>${p[i][0]}</b>${price(p[i][3])}</article>`).join('') || 'Товаров нет'
}

function detail(i) {
    d.innerHTML = `<img src="${i}.jpg"><div class=line><h2>${p[i][0]}</h2><button onclick="d.close()">✕</button></div>${price(p[i][3])} · Размер <select><option>${p[i][2]}</option></select><b>Описание</b><p id=description></p><button class=buy ${busy.includes(i)?'disabled':''} onclick="d.close();toggle(cart,${i})">${busy.includes(i)?availability[i]:cart.includes(i)?'Убрать из корзины':'Добавить в корзину'}</button>`;
    $('#description').textContent = description(i) || 'Описание пока не добавлено';
    d.showModal()
}

function draw() {
    $('nav').innerHTML = names.map((s, i) => `<button class="${i==page?'on':''}" onclick="go(${i})">${s}${i==2&&cart.length?' '+cart.length:''}</button>`).join('')
    main.innerHTML = page ? '<h2>' + names[page] + '</h2>' : '<section class=hero>DROP 01 &nbsp; / &nbsp; ' + ' DROPSTORE<h1>Новый дроп</h1>Каждая вещь в одном экземпляре</section><input placeholder="Поиск по названию и описанию" oninput="q=this.value;refreshFilters()"><div class=tabs>' + cats.map((s, i) => `<button class="${i===cat?'on':''}" onclick="cat=${i};go(0)">${s}</button>`).join('') + '</div>'
    if (page < 2) {
        main.insertAdjacentHTML('beforeend', '<div class=grid></div><div id=paging></div>');
        if (!page) {
            $('input').value = q
            $('.grid').insertAdjacentHTML('beforebegin', filters())
            const inputs = document.querySelectorAll('.filters input')
            inputs[0].value = low;
            inputs[1].value = high
        }
        grid()
    }
    if (page === 2) main.innerHTML += cart.length ? cart.map(i => `<section class="line row"><img src="${i}.jpg"><div><b>${p[i][0]} · ${p[i][2]}</b>${price(p[i][3])}</div><button onclick="toggle(cart,${i})">Удалить</button></section>`).join('') + `<h2>Итого ${sum(cart)}</h2><p>Тестовая заявка останется на этом компьютере. Без оплаты.</p><button class=buy onclick="send({items:cart},this)">Оформить заявку</button>` : 'Корзина пока пуста'
    if (page === 3) {
        main.innerHTML += seller ? '<button onclick="logout()">Выйти из панели</button><details><summary>Товары и цены</summary></details>' : 'Покупатель №' + customer
        if (seller === 'manager') $('details').remove();
        if (!orders.length) main.innerHTML += '<p>Заявок пока нет</p>'
        for (const o of orders) {
            const next = seller ? ({
                'Новая': ['Резерв', 'Отменена'],
                'Резерв': ['Продано', 'Отменена']
            } [o.status] || []) : []
            main.innerHTML += `<section class=row><b>№${o.id} · ${o.status} · ${price(o.total)}</b>
  <small>Покупатель №${o.buyer} ${o.status==='Резерв'&&o.expires?' · до '+new Date(o.expires*1000).toLocaleTimeString():''}</small>
  <p>${o.items.map(i=>p[i][0]+' / '+p[i][2]).join(', ')}</p>
  ${next.map(s=>`<button onclick="send({id:${o.id},status:'${s}'},this)">${s==='Отменена'?'Отменить':s}</button>`).join(' ')}</section>`
        }
    }
    if (page === 3) main.insertAdjacentHTML('beforeend', pagination(historyOffset, historyOffset + (moreOrders ? 21 : orders.length), 20, 'historyAt'))
    if (page === 3 && seller === 'owner') {
        main.insertAdjacentHTML('beforeend', '<button onclick="journal()">Журнал действий</button>')
        const panel = $('details')
        panel.innerHTML += ids.map(i => `<section class="line row"><img src="${i}.jpg"><div><b>${p[i][0]}</b>${p[i][2]}</div><button onclick="editor(${i})">Изменить</button></section>`).join('')
        panel.innerHTML += pagination(offset, total, chunk, 'catalogAt')
        if (window.keepOpen) panel.open = true
        panel.ontoggle = () => {
            window.keepOpen = panel.open
        }
    }
}
async function send(data, btn) {
    btn.disabled = true
    try {
        if (data.items) data.total = data.items.reduce((v, i) => v + p[i][3], 0)
        const result = await api(data.items ? 'create' : 'change', data)
        if (data.items) {
            cart = [];
            persist()
        }
        await go(3)
        if (result.id) $('#msg').textContent = 'Заявка №' + result.id + ' создана'
    } catch (e) {
        await go(page);
        $('#msg').textContent = e.message
    }
    window.scrollTo(0, 0)
}
go(0)
