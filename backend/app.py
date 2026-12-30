"""Loopback-only DropStore development server."""
import json
import secrets
import time
import re
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from backend.store import initialize, buyer_id, transaction, snapshot, mutate, Problem

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT/'shop.sqlite'
PORT = 8779
HOST = f'127.0.0.1:{PORT}'
KEY = secrets.token_urlsafe(24)
admins = {}


class Handler(BaseHTTPRequestHandler):
    def send(self, data, mime='application/json', code=200):
        if not isinstance(data,bytes):
            data=json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('X-Content-Type-Options','nosniff')
        for k,v in self.cookies:
            self.send_header('Set-Cookie',f'{k}={v}; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000')
        self.end_headers()
        self.wfile.write(data)

    def serve(self, post=False):
        self.cookies=[]
        try:
            if self.headers.get('Host')!=HOST:
                raise Problem('Используйте '+HOST,403)
            action=self.path.split('?')[0][1:]
            if not post and (action in ('','index.html') or re.fullmatch('[0-5]\.jpg',action)):
                file=ROOT/'frontend'/(action or 'index.html')
                return self.send(file.read_bytes(),'image/jpeg' if action.endswith('.jpg') else 'text/html;charset=utf-8')
            cookie=SimpleCookie(self.headers.get('Cookie',''))
            buyer=cookie['ds_buyer'].value if 'ds_buyer' in cookie else ''
            session=cookie['ds_admin'].value if 'ds_admin' in cookie else ''
            seller=admins.get(session,0)>time.time()
            if not post:
                if action!='state':
                    raise Problem('Нет страницы',404)
                if not re.fullmatch('[A-Za-z0-9_-]{43}',buyer):
                    buyer=secrets.token_urlsafe(32)
                    self.cookies.append(('ds_buyer',buyer))
                with transaction(DB) as db:
                    result=snapshot(db,buyer_id(db,buyer),seller)
            else:
                if self.headers.get('Origin')!='http://'+HOST or self.headers.get_content_type()!='application/json':
                    raise Problem('Недопустимый источник',403)
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=16000 or not buyer:
                    raise Problem('Обновите страницу')
                payload=json.loads(self.rfile.read(length))
                if action=='login':
                    if not secrets.compare_digest(str(payload['key']).encode(),KEY.encode()):
                        raise Problem('Неверный код продавца',403)
                    session=secrets.token_urlsafe(32)
                    admins[session]=time.time()+8*3600
                    self.cookies.append(('ds_admin',session))
                    result=True
                elif action=='logout':
                    admins.pop(session,None)
                    result=True
                else:
                    with transaction(DB) as db:
                        result=mutate(db,buyer_id(db,buyer),seller,action,payload)
            self.send(result)
        except Problem as ex:
            self.send({'error':str(ex)},code=ex.code)
        except (ValueError,TypeError,KeyError,UnicodeError,RecursionError):
            self.send({'error':'Проверьте данные'},code=400)

    def do_GET(self):
        self.serve()

    def do_POST(self):
        self.serve(True)


if __name__=='__main__':
    server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    initialize(DB,ROOT/'demo.sqlite')
    print('DropStore http://'+HOST,flush=True)
    if __import__('sys').stdout.isatty():
        print('Код продавца:',KEY,flush=True)
    folder=ROOT/'.private'
    folder.mkdir(mode=0o700,exist_ok=True)
    keyfile=folder/'seller.txt'
    keyfile.touch(mode=0o600)
    keyfile.write_text(KEY)
    server.serve_forever()
