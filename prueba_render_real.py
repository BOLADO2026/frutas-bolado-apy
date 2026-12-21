"""Prueba de integración con plantilla y dependencias oficiales, sin datos reales."""
import os,tempfile,hashlib,io
from pathlib import Path
from unittest.mock import patch
from PyPDF2 import PdfReader
os.environ['BOLADO_RENDER_SECRET']='synthetic-'+'a'*64
from main import PedidoPDF,LineaPedido,central_emit,central_status,central_lot,LoteCentral,descargar,central_health
import main

with tempfile.TemporaryDirectory() as t,patch.object(main.os.path,'ismount',return_value=True):
 main.CENTRAL_ROOT=Path(t)/'pdfs'
 main.CENTRAL_REQUIRED=True
 auth='Bearer '+os.environ['BOLADO_RENDER_SECRET']
 lines=[LineaPedido(articulo='ARTICULO PRUEBA '+str(i),bultos='2 KG') for i in range(1,30)]
 p=PedidoPDF(cliente='PRUEBA AISLADA NO OPERATIVA',fecha_entrega='22/12/2026',registro='PRUEBA_0001',lineas=lines)
 a=central_emit('a'*48,p,auth);b=central_status('a'*48,auth);assert a==b
 raw=descargar(a['filename']).body
 assert hashlib.sha256(raw).hexdigest()==a['sha256']
 reader=PdfReader(io.BytesIO(raw));assert len(reader.pages)==2
 assert 'ARTICULO PRUEBA 29' in reader.pages[1].extract_text()
 p.registro='PRUEBA_0002';c=central_emit('b'*48,p,auth)
 lot=central_lot(LoteCentral(archivos=[a['filename'],c['filename']]),auth)
 rr=descargar(lot['filename']).body;assert len(PdfReader(io.BytesIO(rr)).pages)==4
 for f in (lambda: main.legacy_gate(), lambda:central_status('a'*48,None)):
  try:f();raise AssertionError('Ruta insegura disponible')
  except main.HTTPException as e:assert e.status_code in (403,409)
 print('OK plantilla original: paginación, SHA de descarga, lote, dos registros, rutas antiguas bloqueadas')
