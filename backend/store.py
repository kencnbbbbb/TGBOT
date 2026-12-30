"""One local shop. Every write and expiry check holds a single SQLite transaction."""
import json
import sqlite3
import time
from contextlib import contextmanager

PRODUCTS = [
    ('Denim Classic',2,'W32',5900,'Джинсы из тёмного денима. Размер по талии W32.'),
    ('Nike Red',1,'43',11900,'Красные кроссовки с белой подошвой и сетчатым верхом.'),
    ('Gucci Marmont',3,'One size',34900,'Чёрная стёганая сумка с золотистой цепочкой.'),
    ('Nike Wheat',1,'42',12900,'Кеды в карамельном оттенке с контрастными деталями.'),
    ('Leather Biker',2,'L',15900,'Чёрная косуха с металлическими молниями.'),
    ('Grey Hoodie',2,'M',4900,'Серое худи с капюшоном свободного кроя.'),
]
NEW, HELD, CANCELLED, SOLD = 'Новая','Резерв','Отменена','Продано'


class Problem(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


@contextmanager
def transaction(path):
    db = sqlite3.connect(path, timeout=8)
    db.row_factory = sqlite3.Row
    try:
        db.execute('BEGIN IMMEDIATE')
        db.execute('UPDATE orders SET status=? WHERE status=? AND expires<=?',
                   (CANCELLED, HELD, int(time.time())))
        yield db
        db.commit()
    finally:
        db.close()


def initialize(path, legacy=None):
    db = sqlite3.connect(path)
    try:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('PRAGMA user_version').fetchone()[0]:
            return
        db.execute('CREATE TABLE products(id INTEGER PRIMARY KEY,name TEXT,category INTEGER,size TEXT,price INTEGER,description TEXT)')
        db.executemany('INSERT INTO products VALUES(?,?,?,?,?,?)',
                       [(i,*row) for i,row in enumerate(PRODUCTS)])
        db.execute('CREATE TABLE buyers(id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL)')
        db.execute('''CREATE TABLE orders(id INTEGER PRIMARY KEY,buyer INTEGER,items TEXT,
                   total INTEGER,status TEXT,created INTEGER,expires INTEGER)''')
        db.execute('CREATE INDEX by_buyer ON orders(buyer,created)')
        db.execute('CREATE INDEX by_status ON orders(status,expires)')
        if legacy and legacy.exists():
            old = sqlite3.connect(legacy)
            try:
                tables = {r[0] for r in old.execute("SELECT name FROM sqlite_master")}
                if 'descriptions' in tables:
                    db.executemany('UPDATE products SET description=? WHERE id=?',
                                   old.execute('SELECT body,product FROM descriptions'))
                if 'orders' in tables:
                    for oid,token,items,status in old.execute('SELECT id,buyer,items,status FROM orders'):
                        uid = buyer_id(db,token)
                        total = sum(PRODUCTS[i][3] for i in json.loads(items))
                        db.execute('INSERT INTO orders VALUES(?,?,?,?,?,0,NULL)',(oid,uid,items,total,status))
            finally:
                old.close()
        db.execute('PRAGMA user_version=1')
        db.commit()
    finally:
        db.close()


def buyer_id(db,token):
    db.execute('INSERT OR IGNORE INTO buyers(token) VALUES(?)',(token,))
    return db.execute('SELECT id FROM buyers WHERE token=?',(token,)).fetchone()[0]


def occupied(db):
    return {i:r['status'] for r in db.execute('SELECT items,status FROM orders WHERE status IN (?,?)',
                                            (HELD,SOLD)) for i in json.loads(r['items'])}


def snapshot(db,uid,seller):
    query = 'SELECT * FROM orders'
    rows = db.execute(query+('' if seller else ' WHERE buyer=?')+' ORDER BY id DESC',
                      () if seller else (uid,))
    orders = [dict(dict(row),items=json.loads(row['items'])) for row in rows]
    return dict(buyer=uid,seller=seller,orders=orders,busy=occupied(db),
                products=[dict(r) for r in db.execute('SELECT * FROM products ORDER BY id')])


def mutate(db,uid,seller,action,data):
    if not isinstance(data,dict):
        raise Problem('Ожидается объект')
    now = int(time.time())
    if action=='create':
        items = data.get('items')
        if (not isinstance(items,list) or not 1<=len(items)<=10 or
            any(type(i)!=int for i in items) or len(set(items))!=len(items)):
            raise Problem('Некорректная корзина')
        prices = dict(db.execute('SELECT id,price FROM products'))
        if not set(items)<=prices.keys():
            raise Problem('Товар не найден',404)
        if db.execute('SELECT 1 FROM orders WHERE buyer=? AND status=?',(uid,NEW)).fetchone():
            raise Problem('Уже есть заявка на рассмотрении',409)
        for seconds,limit in [(300,1),(3600,3),(86400,5)]:
            if db.execute('SELECT count(*) FROM orders WHERE buyer=? AND created>?',
                          (uid,now-seconds)).fetchone()[0]>=limit:
                raise Problem('Лимит заявок. Попробуйте позже',429)
        if set(items)&occupied(db).keys():
            raise Problem('Товар уже занят',409)
        total = sum(prices[i] for i in items)
        if data.get('total')!=total:
            raise Problem('Цена изменилась. Проверьте корзину',409)
        cur = db.execute('INSERT INTO orders(buyer,items,total,status,created) VALUES(?,?,?,?,?)',
                         (uid,json.dumps(items),total,NEW,now))
        return {'id':cur.lastrowid}
    if not seller:
        raise Problem('Только для продавца',403)
    oid = data.get('id')
    if type(oid)!=int or not 0<=oid<2**63:
        raise Problem('Некорректный номер')
    if action=='edit':
        text,price = data.get('description'),data.get('price')
        if not isinstance(text,str) or len(text)>1200 or type(price)!=int or not 1<=price<=100000000:
            raise Problem('Проверьте цену и описание')
        if not db.execute('UPDATE products SET description=?,price=? WHERE id=?',
                          (text.strip(),price,oid)).rowcount:
            raise Problem('Товар не найден',404)
    elif action=='change':
        status = data.get('status')
        row = db.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        if not row:
            raise Problem('Заявка не найдена',404)
        if status not in {NEW:[HELD,CANCELLED],HELD:[SOLD,CANCELLED]}.get(row['status'],[]):
            raise Problem('Этот переход недоступен',409)
        if status==HELD and set(json.loads(row['items']))&occupied(db).keys():
            raise Problem('Товар уже занят',409)
        db.execute('UPDATE orders SET status=?,expires=? WHERE id=?',
                   (status,now+1800 if status==HELD else None,oid))
    else:
        raise Problem('Нет такого действия',404)
    return {'ok':True}
