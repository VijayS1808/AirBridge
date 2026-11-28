import unittest
from core import endpoint, pairing_identity, devices, mirror_args

class CoreTests(unittest.TestCase):
    def test_endpoint(self):
        self.assertEqual(endpoint('192.168.1.4:12345'), '192.168.1.4:12345')
        for bad in ['-x:1','host;rm:80','192.168.1.4:0','192.168.1.4:99999','example.com:22']:
            with self.assertRaises(ValueError): endpoint(bad)
    def test_qr(self):
        a,p,q = pairing_identity(); self.assertEqual(q,f'WIFI:T:ADB;S:{a};P:{p};;'); self.assertEqual(len(p),10); self.assertTrue(p.isdigit()); self.assertNotEqual(pairing_identity()[0],a)
    def test_devices(self):
        self.assertEqual(devices('List of devices attached\na device\nb unauthorized\nc offline\n'),['a'])
    def test_command(self):
        args=mirror_args('serial','Balanced',False,False,True,'/tmp/a b.mkv')
        self.assertIn('--no-audio',args); self.assertIn('--no-control',args); self.assertEqual(args[-1],'/tmp/a b.mkv')
        with self.assertRaises(ValueError): mirror_args('-bad','Balanced')
