"""Regresión de fecha ausente en la plantilla original V3, sin red ni producción."""
import os, tempfile, io, hashlib
from pathlib import Path
from unittest.mock import patch
from PyPDF2 import PdfReader
os.environ['BOLADO_RENDER_SECRET']='synthetic-'+'b'*64
import main
from main import PedidoPDF, LineaPedido, LoteCentral, central_emit, central_lot, descargar
NOTICE='REVISAR FECHA DE ENTREGA'
def text_at(page,x,y):
    texts=[]
    def visit(s,cm,tm,font,size):
        if abs(tm[4]-float(x))<0.1 and abs(tm[5]-float(y))<0.1 and s.strip(): texts.append(s.strip())
    page.extract_text(visitor_text=visit)
    return texts
with tempfile.TemporaryDirectory() as t, patch.object(main.os.path,'ismount',return_value=True):
    main.CENTRAL_ROOT=Path(t)/'pdfs'
    main.CENTRAL_REQUIRED=True
    auth='Bearer '+os.environ['BOLADO_RENDER_SECRET']
    coord=main.cargar_coord()
    files=[]
    note3=['INSTRUCCION OPERATIVA UNO','INSTRUCCION OPERATIVA DOS','INSTRUCCION OPERATIVA TRES']
    for i in range(17):
        notes=note3 if i==0 else ([NOTICE] if i==1 else [])
        d='' if i<5 else '05/01/2099'
        p=PedidoPDF(cliente='CENTRO ENSAYO '+str(i),fecha_entrega=d,registro='SINTETICO_'+str(i),lineas=[LineaPedido(articulo='PERA DE ENSAYO',bultos='2 KG',precio='1,20')],observaciones=notes)
        key=hashlib.sha256(str(i).encode()).hexdigest()[:48]
        r=central_emit(key,p,auth)
        assert r['estado']=='GENERADO',r
        raw=descargar(r['filename']).body
        assert hashlib.sha256(raw).hexdigest()==r['sha256']
        pages=PdfReader(io.BytesIO(raw)).pages
        assert len(pages)==(2 if i==0 else 1)
        txt=pages[0].extract_text()
        assert 'PERA DE ENSAYO' in txt and '2 KG' in txt and '1,20' in txt
        assert bool(text_at(pages[0],coord['FECHA_ENTREGA_X'],coord['FECHA_ENTREGA_Y']))==bool(d)
        if i<5: assert txt.count(NOTICE)==1,txt
        else: assert NOTICE not in txt
        if i==0:
            rest=pages[1].extract_text()
            assert 'PERA DE ENSAYO' not in rest and NOTICE in rest
            assert all(x in txt+rest for x in note3)
        assert central_emit(key,p,auth)==r
        files.append(r['filename'])
    grouped=central_lot(LoteCentral(archivos=files),auth)
    assert grouped['total_pedidos']==17
    assert len(PdfReader(io.BytesIO(descargar(grouped['filename']).body)).pages)==18
    print('PASS V3: 17 pedidos, 5 fechas realmente vacías, aviso por hoja, continuación de observaciones sin artículos repetidos, precios, huella y lote.')
