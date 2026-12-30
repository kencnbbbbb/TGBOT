const shop = location.pathname.split('/')[1]
const saved = k => {
    try {
        const a = JSON.parse(localStorage.getItem(shop + ':' + k));
        return Array.isArray(a) ? [...new Set(a)] : []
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
    a.includes(i) ? a.splice(a.indexOf(i), 1) : a.push(i);
    persist();
    draw()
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
async function go(n) {
    const current = ++generation;
    $('#msg').textContent = ''
    try {
        const state = await api('state')
        if (current !== generation) return
        $('header strong').textContent = state.name
        document.documentElement.style.setProperty('--accent', state.accent)
        document.documentElement.style.setProperty('--ink', shop === 'archive' ? '#111' : 'white')
        p = [];
        desc = {}
        for (const item of state.products) {
            p[item.id] = [item.name, item.category, item.size, item.price]
            desc[item.id] = item.description
        }
        ids = state.products.map(x => x.id).reverse()
        cart = cart.filter(i => ids.includes(i))
        fav = fav.filter(i => ids.includes(i))
        orders = state.orders;
        availability = state.busy;
        busy = Object.keys(availability).map(Number)
        seller = state.seller;
        customer = state.buyer
        $('header button').textContent = seller ? 'Управление ↗' : 'Продавец ↗'
        page = n;
        draw()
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
        await go(3)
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
    draw()
}

function filters() {
    return `<section class=filters>
 <label>От, ₽<input type=number min=0 placeholder="0" oninput="low=this.value;grid()"></label>
 <label>До, ₽<input type=number min=0 placeholder="Без лимита" oninput="high=this.value;grid()"></label>
 <label>Размер<select onchange="size=this.value;grid()"><option value="">Все</option>${p.map(x=>`<option ${x[2]===size?'selected':''}>${x[2]}</option>`).join('')}</select></label>
 </section><div class="line tools"><label><input type=checkbox ${available?'checked':''} onchange="available=this.checked;grid()"> В наличии</label>
 <select aria-label="Сортировка" onchange="sort=this.selectedIndex;grid()">${['По умолчанию','Сначала дешевле','Сначала дороже'].map((x,i)=>`<option ${i===sort?'selected':''}>${x}</option>`).join('')}</select></div>
 <div class=line><small id=count></small><button class=clear onclick="resetFilters()">Сбросить фильтры</button></div>`
}

function grid() {
    let a = ids.filter(i => page === 1 ? fav.includes(i) :
        (!cat || p[i][1] === cat) && (!size || size === p[i][2]) && (!available || !busy.includes(i)) &&
        p[i][3] >= Number(low) && (!high || p[i][3] <= Number(high)) &&
        (p[i][0] + ' ' + description(i)).toLowerCase().includes(q.trim().toLowerCase()))
    if (!page) {
        if (sort) a.sort((i, j) => (sort === 1 ? 1 : -1) * (p[i][3] - p[j][3]))
        $('#count').textContent = high && +low > +high ? 'Проверь диапазон цен' : 'Найдено: ' + a.length
    }
    $('.grid').innerHTML = a.map(i => `<article onclick="detail(${i})"><img src="${i}.jpg" alt="${p[i][0]}"><button aria-label="Избранное" onclick="event.stopPropagation();toggle(fav,${i})">${fav.includes(i)?'♥':'♡'}</button><small>${busy.includes(i)?availability[i]:p[i][2]}</small><b>${p[i][0]}</b>${price(p[i][3])}</article>`).join('') || 'Товаров нет'
}

function detail(i) {
    d.innerHTML = `<img src="${i}.jpg"><div class=line><h2>${p[i][0]}</h2><button onclick="d.close()">✕</button></div>${price(p[i][3])} · Размер <select><option>${p[i][2]}</option></select><b>Описание</b><p id=description></p><button class=buy ${busy.includes(i)?'disabled':''} onclick="d.close();toggle(cart,${i})">${busy.includes(i)?availability[i]:cart.includes(i)?'Убрать из корзины':'Добавить в корзину'}</button>`;
    $('#description').textContent = description(i) || 'Описание пока не добавлено';
    d.showModal()
}

function draw() {
    $('nav').innerHTML = names.map((s, i) => `<button class="${i==page?'on':''}" onclick="go(${i})">${s}${i==2&&cart.length?' '+cart.length:''}</button>`).join('')
    main.innerHTML = page ? '<h2>' + names[page] + '</h2>' : '<section class=hero>DROP 01 &nbsp; / &nbsp; ' + ids.length + ' ПОЗИЦИЙ<h1>Новый дроп</h1>Каждая вещь в одном экземпляре</section><input placeholder="Поиск по названию и описанию" oninput="q=this.value;grid()"><div class=tabs>' + cats.map((s, i) => `<button class="${i===cat?'on':''}" onclick="cat=${i};draw()">${s}</button>`).join('') + '</div>'
    if (page < 2) {
        main.insertAdjacentHTML('beforeend', '<div class=grid></div>');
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
    if (page === 3 && seller === 'owner') {
        const panel = $('details')
        panel.innerHTML += ids.map(i => `<section class="line row"><img src="${i}.jpg"><div><b>${p[i][0]}</b>${p[i][2]}</div><button onclick="editor(${i})">Изменить</button></section>`).join('')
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
