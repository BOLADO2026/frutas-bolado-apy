"""Validación aislada del adaptador de emisión. No toca los PDFs productivos."""
import tempfile,hashlib,concurrent.futures,unittest,os
from pathlib import Path
from reportlab.pdfgen import canvas
from render_idempotente import Renderer

class TestRenderer(unittest.TestCase):
 def test_concurrente_reinicio(self):
  with tempfile.TemporaryDirectory() as t:
   r=Renderer(t);key='a'*48;calls=[];original=[]
   def draw(p,path):
    calls.append(1);c=canvas.Canvas(str(path));c.drawString(10,10,'PRUEBA AISLADA');c.save();original.append(path.read_bytes())
   with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:out=list(ex.map(lambda _:r.emitir(key,{'registro':'PRUEBA'},draw),range(12)))
   self.assertEqual(len(calls),1);r=Renderer(t);d=r.consultar(key);self.assertEqual(d['estado'],'GENERADO');self.assertEqual(d['sha256'],hashlib.sha256(original[0]).hexdigest());self.assertEqual(r.emitir(key,{'registro':'PRUEBA'},draw),d);self.assertEqual(r.read(key),original[0]);self.assertTrue(r.compressed(key).is_file())
   with self.assertRaises(ValueError):r.emitir(key,{'registro':'DISTINTO'},draw)
 def test_caida_antes_confirmar(self):
  with tempfile.TemporaryDirectory() as t:
   r=Renderer(t);key='b'*48;calls=[]
   def fail(p,x):calls.append(1);raise TimeoutError()
   with self.assertRaises(TimeoutError):r.emitir(key,{},fail)
   r=Renderer(t);self.assertEqual(r.consultar(key)['estado'],'RESULTADO INCIERTO');r.emitir(key,{},fail);self.assertEqual(len(calls),1)
if __name__=='__main__':unittest.main(verbosity=2)
