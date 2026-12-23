"""Verifica el nuevo marcaje sólo con activación expresa y datos sintéticos."""
import os,tempfile,hashlib,io
from pathlib import Path
from unittest.mock import patch
from PyPDF2 import PdfReader
os.environ['BOLADO_RENDER_SECRET']='synthetic-'+'a'*64
import main,marcajes86 as m
auth='Bearer '+os.environ['BOLADO_RENDER_SECRET']
def text(result):
    raw=main.descargar(result['filename']).body
    assert hashlib.sha256(raw).hexdigest()==result['sha256']
    return PdfReader(io.BytesIO(raw)).pages[0].extract_text()
with tempfile.TemporaryDirectory() as t,patch.object(main.os.path,'ismount',return_value=True):
    main.CENTRAL_ROOT=Path(t)/'pdfs'
    main.CENTRAL_REQUIRED=True
    p=main.PedidoPDF(cliente='PRUEBA NO OPERATIVA',fecha_entrega='24/12/2026',registro='PRUEBA_0001',lineas=[main.LineaPedido(articulo=x,bultos='2 KG') for x in ('ACELGA ROJA','CHAMPIÑÓN PORTOBELLO','SANDÍA','ENDIVIA')])
    os.environ.pop('BOLADO_MARCAJES_V2',None)
    old=main.central_emit('a'*48,p,auth)
    assert '(MADRID)' not in text(old)
    os.environ['BOLADO_MARCAJES_V2']='1'
    assert main.central_emit('a'*48,p,auth)==old
    new=main.central_emit('b'*48,p,auth)
    txt=text(new)
    for tag in ('MADRID','REVISAR','TEMPORADA'):assert txt.count('('+tag+')')==1
    assert txt.count('2 KG')==4
    invalid=p.model_copy(deep=True)
    invalid.lineas[0].articulo='X'*170
    try:main.central_emit('c'*48,invalid,auth);raise AssertionError('aceptó artículo desbordado')
    except main.HTTPException as e:assert e.status_code==400
    assert main.central_status('c'*48,auth)['estado']=='NO LOCALIZADO'
    assert len(m.LOOKUP)==216
    for name in m.LOOKUP:m.layout(name.upper())
    assert m.classification('X123 - ACELGA ROJA')==m.classification('ACELGA ROJA')
    assert m.classification('ACELGA ROJA EXTRA') is None
print('PASS: 216 clasificaciones, activación opt-in, histórico intacto, desbordamiento bloqueado antes de reserva')
