import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import app


class ApiTest(unittest.TestCase):
    def test_order_and_permissions(self):
        with tempfile.TemporaryDirectory() as tmp, app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler) as server:
            host='127.0.0.1:'+str(server.server_port)
            with patch.object(app,'HOST',host), patch.object(app,'DB',Path(tmp)/'test.sqlite'):
                app.initialize(app.DB)
                threading.Thread(target=server.serve_forever,daemon=True).start()
                sessions={'a':{},'b':{}}
                def call(user,path,data=None,status=200):
                    cookies=sessions[user]
                    headers={'Origin':'http://'+host,'Content-Type':'application/json',
                             'Cookie':'; '.join(cookies.values())}
                    conn=http.client.HTTPConnection(host,timeout=4)
                    conn.request('POST' if data else 'GET','/'+path,json.dumps(data) if data else None,headers)
                    res=conn.getresponse()
                    for key,value in res.getheaders():
                        if key.lower()=='set-cookie':
                            cookies[value.split('=')[0]]=value.split(';')[0]
                    result=json.loads(res.read())
                    conn.close()
                    self.assertEqual(res.status,status,result)
                    return result
                try:
                    call('a','state')
                    order=call('a','create',dict(items=[0],total=5900))
                    self.assertFalse(call('b','state')['orders'])
                    patch_order=dict(id=order['id'],status='Резерв')
                    call('b','change',patch_order,403)
                    call('b','login',dict(key='invalid'),403)
                    call('b','login',dict(key=app.KEY))
                    call('b','change',patch_order)
                    self.assertEqual(call('a','state')['busy']['0'],'Резерв')
                    call('b','change',dict(id=order['id'],status='Продано'))
                    self.assertEqual(call('a','state')['orders'][0]['status'],'Продано')
                    call('b','logout',{'exit':True})
                    self.assertFalse(call('b','state')['seller'])
                finally:
                    server.shutdown()
