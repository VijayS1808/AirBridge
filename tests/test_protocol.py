import hashlib
import http.client
import json
import os
from pathlib import Path
import ssl
import sys
import tempfile
import threading
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'desktop'))
from core import State, Server

class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.events=[]
        self.state=State(self.tmp.name,lambda k,d:self.events.append((k,d)))
        self.server=Server(('127.0.0.1',0),self.state)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.token=None
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.tmp.cleanup()
    def request(self,method,path,body=None,headers=None,raw=False):
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname=False;context.verify_mode=ssl.CERT_REQUIRED
        context.load_verify_locations(str(self.state.cert))
        conn=http.client.HTTPSConnection('127.0.0.1',self.server.server_port,context=context,timeout=5)
        fields=headers or {}
        if self.token:fields['Authorization']='Bearer '+self.token
        if body is not None and not raw:body=json.dumps(body).encode();fields['Content-Type']='application/json'
        conn.request(method,path,body,fields);response=conn.getresponse()
        result=(response.status,response.read(),dict(response.getheaders()));conn.close();return result
    def pair(self):
        status,body,_=self.request('POST','/pair',{'code':self.state.pair_code,'name':'Test Android'})
        self.assertEqual(status,200);data=json.loads(body);self.token=data['token'];return data['device']
    def test_pairing_auth_single_use_expiry_and_revoke(self):
        self.assertEqual(self.request('GET','/state')[0],401)
        code=self.state.pair_code;device=self.pair()
        self.assertEqual(self.request('POST','/pair',{'code':code})[0],400)
        self.assertEqual(self.request('GET','/state')[0],200)
        saved=json.loads(self.state.db.read_text())
        self.assertNotIn(self.token,self.state.db.read_text());self.assertEqual(saved[device]['hash'],hashlib.sha256(self.token.encode()).hexdigest())
        self.state.revoke(device);self.assertEqual(self.request('GET','/state')[0],401)
        self.state.pair_expires=0
        self.assertEqual(self.request('POST','/pair',{'code':self.state.pair_code})[0],400)
    def test_upload_download_ranges_and_name_safety(self):
        self.pair();payload=bytes(range(256))*5000
        status,body,_=self.request('POST','/upload',payload,{'X-Filename':'../../unsafe%2Fname.bin'},True)
        self.assertEqual(status,201);ident=json.loads(body)['id']
        path=Path(self.state.files[ident]['path']);self.assertEqual(path.parent,self.state.received)
        self.assertEqual(path.read_bytes(),payload)
        status,data,_=self.request('GET','/files/'+ident);self.assertEqual(data,payload)
        status,data,headers=self.request('GET','/files/'+ident,headers={'Range':'bytes=100-199'})
        self.assertEqual((status,data),(206,payload[100:200]));self.assertEqual(headers['Content-Range'],f'bytes 100-199/{len(payload)}')
        self.assertEqual(self.request('GET','/files/'+ident,headers={'Range':'bytes=99999999-'})[0],416)
        self.assertEqual(self.request('GET','/files/../../etc/passwd')[0],404)
        items=json.loads(self.request('GET','/state')[1])['files'];self.assertNotIn('path',items[0])
    def test_clipboard_controls_and_event_cursor(self):
        device=self.pair()
        self.assertEqual(self.request('POST','/clipboard',{'text':'नमस्कार Vijay'})[0],200)
        self.assertEqual(self.state.clipboard,'नमस्कार Vijay')
        self.assertEqual(self.request('POST','/pc-control',{'action':'rm -rf /'})[0],400)
        self.assertEqual(self.request('POST','/pc-control',{'action':'play-file','file':'missing'})[0],400)
        self.assertEqual(self.request('POST','/pc-control',{'action':'pause'})[0],200)
        self.state.send(device,'clipboard',text='hello')
        events=json.loads(self.request('GET','/state?after=0')[1])['events'];self.assertEqual(len(events),1)
        self.assertEqual(json.loads(self.request('GET','/state?after='+str(events[0]['id']))[1])['events'],[])
    def test_limits_and_empty_files(self):
        self.pair()
        self.assertEqual(self.request('POST','/clipboard',{'text':'x'*16001})[0],400)
        status,body,_=self.request('POST','/upload',b'',{'X-Filename':'empty'},True)
        self.assertEqual(status,201)
        status,data,_=self.request('GET','/files/'+json.loads(body)['id']);self.assertEqual((status,data),(200,b''))
        self.assertEqual(self.request('POST','/upload',b'',{'Content-Length':str(4*1024**3+1)},True)[0],413)
    def test_persisted_device_and_certificate(self):
        device=self.pair();loaded=State(self.tmp.name)
        self.assertEqual(loaded.authenticate(self.token),device)
        self.assertEqual(loaded.fingerprint,self.state.fingerprint)
        self.assertNotEqual(loaded.session,self.state.session)
        self.assertEqual(os.stat(self.state.key).st_mode&0o777,0o600)

if __name__=='__main__':unittest.main()
