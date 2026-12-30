from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import sqlite3,json,secrets,pathlib
root=pathlib.Path(__file__).resolve().parents[1]
def connect():
    db=sqlite3.connect(root/'demo.sqlite')
    db.execute('create table if not exists orders(id integer primary key, buyer text, items text, status text)')
    db.execute('create table if not exists descriptions(product integer primary key, body text not null)')
    return db
class Handler(BaseHTTPRequestHandler):
    def send(self,data,typ='application/json',code=200):
        if not isinstance(data,bytes):data=json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type',typ)
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        name=self.path.split('?')[0][1:] or 'index.html'
        if name=='descriptions':
            with connect() as db:self.send(dict(db.execute('select product,body from descriptions')))
        elif name=='orders':
            with connect() as db:self.send(db.execute('select id,items,status from orders order by id desc').fetchall())
        elif name in ['index.html']+[str(i)+'.jpg' for i in range(6)]:
            self.send((root/'frontend'/name).read_bytes(),'text/html; charset=utf-8' if name.endswith('html') else 'image/jpeg')
        else:self.send_error(404)
    def do_POST(self):
        if self.headers.get('Origin')!='http://127.0.0.1:8778' or self.path not in ('/orders','/descriptions'):return self.send_error(403)
        try:
            n=int(self.headers['Content-Length'])
            if not 0<n<16000:raise ValueError
            x=json.loads(self.rfile.read(n))
            if self.path=='/descriptions':
                i,body=x['product'],x['body']
                if type(i)!=int or not 0<=i<6 or not isinstance(body,str) or len(body)>1200:raise ValueError
                with connect() as db:
                    db.execute('insert or replace into descriptions values(?,?)',(i,body.strip()))
                return self.send(True)
            with connect() as db:
                db.execute('begin immediate')
                busy={i for row, in db.execute("select items from orders where status='Резерв'") for i in json.loads(row)}
                if 'items' in x:
                    items=x['items']; buyer=x['buyer']
                    if not (isinstance(items,list) and 0<len(items)<=6 and all(type(i)==int and 0<=i<6 for i in items) and len(set(items))==len(items) and isinstance(buyer,str) and buyer):raise ValueError
                    if db.execute("select 1 from orders where buyer=? and status='Новая'",(buyer,)).fetchone():return self.send('Уже есть заявка на рассмотрении')
                    if busy.intersection(items):return self.send('Товар уже в резерве')
                    db.execute("insert into orders(buyer,items,status) values(?,?,'Новая')",(buyer,json.dumps(items)))
                else:
                    status=x['status']
                    if status not in ['Резерв','Отменена']:raise ValueError
                    items,old=db.execute('select items,status from orders where id=?',(x['id'],)).fetchone()
                    if status=='Резерв' and (old!='Новая' or busy.intersection(json.loads(items))):return self.send('Резерв недоступен')
                    db.execute('update orders set status=? where id=?',(status,x['id']))
            self.send(True)
        except (ValueError,TypeError,KeyError,AssertionError):self.send_error(400)
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8778),Handler).serve_forever()
