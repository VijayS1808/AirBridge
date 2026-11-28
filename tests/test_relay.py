import json
import unittest
import urllib.request
import urllib.error
from relay import Relay

class RelayTests(unittest.TestCase):
    def setUp(self): self.r=Relay('127.0.0.1'); self.base=f'http://127.0.0.1:{self.r.port}'
    def tearDown(self): self.r.close()
    def request(self,path,token='',data=None):
        req=urllib.request.Request(self.base+path,headers={'Authorization':'Bearer '+token},data=json.dumps(data).encode() if data is not None else None)
        try:
            with urllib.request.urlopen(req,timeout=3) as r:return r.status,r.read()
        except urllib.error.HTTPError as e: return e.code,e.read()
    def test_auth_and_roles(self):
        self.assertEqual(self.request('/api/offer')[0],403)
        self.assertEqual(self.request('/api/offer',self.r.viewer,{})[0],404)
        self.assertEqual(self.request('/api/answer',self.r.admin,{})[0],404)
    def test_exchange_and_reset(self):
        offer={'type':'offer','sdp':'test'}; answer={'type':'answer','sdp':'test'}
        self.assertEqual(self.request('/api/offer',self.r.admin,offer)[0],200)
        self.assertEqual(json.loads(self.request('/api/offer',self.r.viewer)[1]),offer)
        self.assertEqual(self.request('/api/answer',self.r.viewer,answer)[0],200)
        self.assertEqual(self.request('/api/answer',self.r.viewer,answer)[0],409)
        self.assertEqual(json.loads(self.request('/api/answer',self.r.admin)[1]),answer)
        self.request('/api/reset',self.r.admin,{})
        self.assertEqual(json.loads(self.request('/api/offer',self.r.viewer)[1]),None)
    def test_bad_sdp_and_page(self):
        self.assertEqual(self.request('/api/offer',self.r.admin,{'type':'offer'})[0],400)
        status,html=self.request('/view');self.assertEqual(status,200);self.assertIn(b'AirBridge',html)
    def test_new_session_tokens(self):
        other=Relay('127.0.0.1')
        try:self.assertNotEqual(other.viewer,self.r.viewer)
        finally:other.close()
