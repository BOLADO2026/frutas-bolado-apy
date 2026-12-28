from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from typing import List, Optional
from pathlib import Path
from uuid import uuid4
from datetime import datetime
import json
import tempfile
import os, hmac, re, tarfile, hashlib, urllib.request, shutil
from urllib.parse import quote
from render_idempotente import Renderer

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from PyPDF2 import PdfReader, PdfWriter


BASE_URL = "https://frutas-bolado-apy.onrender.com"

ROOT = Path(__file__).parent
PLANTILLA_PATH = ROOT / "PLANTILLA" / "PLANTILLA_BOLADO_DEFINITIVA_IMPRIMIR.pdf"
COORD_PATH = ROOT / "COORDENADAS" / "coordenadas_bolado_v3.json"
OUTPUT_DIR = ROOT / "tmp_pdfs"
OUTPUT_DIR.mkdir(exist_ok=True)
CENTRAL_ROOT = Path(os.getenv("BOLADO_PDF_ROOT", "/datos/pdfs"))
CENTRAL_REQUIRED = os.getenv("BOLADO_CENTRAL_REQUIRED") == "1"

def central_auth(authorization):
    secret = os.getenv("BOLADO_RENDER_SECRET", "")
    if len(secret) < 48 or not hmac.compare_digest(authorization or "", "Bearer " + secret):
        raise HTTPException(status_code=403, detail="Emisión autorizada exclusivamente por el registro central")

def central_renderer():
    # Fallo cerrado: el directorio debe estar debajo de un volumen realmente montado.
    if not os.path.ismount(CENTRAL_ROOT.parent):
        raise HTTPException(status_code=503, detail="Almacenamiento persistente no disponible")
    return Renderer(CENTRAL_ROOT)

def legacy_gate():
    if CENTRAL_REQUIRED:
        raise HTTPException(status_code=409, detail="Emisión central obligatoria: utilice BOLADO360 autenticado")



app = FastAPI(
    title="FRUTAS BOLADO API",
    version="1.0.0",
    servers=[
        {
            "url": "https://frutas-bolado-apy.onrender.com"
        }
    ]
)


class LineaPedido(BaseModel):
    articulo: str
    bultos: Optional[str] = ""
    precio: Optional[str] = ""


class PedidoPDF(BaseModel):
    cliente: str
    codigo: Optional[str] = ""
    numero_pedido: Optional[str] = ""
    fecha_entrega: str
    registro: str
    lineas: List[LineaPedido]
    observaciones: Optional[List[str]] = []

class LotePDF(BaseModel):
    lote: str
    pedidos: List[PedidoPDF]

def cargar_coord():
    if not COORD_PATH.exists():
        raise HTTPException(status_code=500, detail="No existe coordenadas_bolado_v3.json")

    with open(COORD_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def validar_base():
    if not PLANTILLA_PATH.exists():
        raise HTTPException(status_code=500, detail="No existe plantilla oficial")

    if not COORD_PATH.exists():
        raise HTTPException(status_code=500, detail="No existe mapa de coordenadas")


def generar_pdf_archivo(pedido: PedidoPDF, output_path: Path):
    validar_base()
    coord = cargar_coord()

    max_lineas = int(coord.get("MAX_LINEAS", 28))

    if not pedido.lineas:
        raise HTTPException(status_code=400, detail="Pedido sin líneas")

    observaciones = list(pedido.observaciones or [])
    # La fecha ausente es distinta de una fecha errónea. La validación y el
    # régimen provisional son responsabilidad del registro autenticado.
    # El renderizador preserva exactamente la plantilla y sus coordenadas V3.
    fecha_vacia = pedido.fecha_entrega == ""
    aviso = "REVISAR FECHA DE ENTREGA"
    if fecha_vacia:
        if len(observaciones) > 5:
            raise HTTPException(status_code=400, detail="Máximo 5 observaciones de revisión de fecha")
        if not any(re.search(r'\bREVISAR FECHA DE ENTREGA\b', o, re.I) for o in observaciones):
            if len(observaciones) >= 5:
                raise HTTPException(status_code=400, detail="Aviso de fecha no verificable")
            observaciones.append(aviso)
    elif len(observaciones) > 3:
        raise HTTPException(status_code=400, detail="Máximo 3 líneas de observaciones")

    extra = []
    if len(observaciones) > 3:
        # Todas las instrucciones sobreviven. El aviso aparece en cada hoja
        # de artículos; la continuación no contiene artículos ni cantidades.
        idx = next(i for i, o in enumerate(observaciones) if re.search(r'\bREVISAR FECHA DE ENTREGA\b', o, re.I))
        notice = observaciones[idx]
        resto = observaciones[:idx] + observaciones[idx+1:]
        observaciones = [notice] + resto[:2]
        extra = [aviso] + resto[2:]

    paginas = [
        (pedido.lineas[i:i + max_lineas], observaciones)
        for i in range(0, len(pedido.lineas), max_lineas)
    ]
    if extra:
        paginas.append(([], extra))

    writer = PdfWriter()

    for pagina_lineas, observaciones_pagina in paginas:
        overlay_tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
        overlay_path = Path(overlay_tmp.name)
        overlay_tmp.close()

        c = canvas.Canvas(str(overlay_path), pagesize=A4)

        c.setFont("Helvetica-Bold", 10.8)
        c.drawString(float(coord["CLIENTE_X"]), float(coord["CLIENTE_Y"]), pedido.cliente)

        if pedido.codigo:
            c.setFont("Helvetica-Bold", 10.5)
            c.drawString(float(coord["TCODIGO_X"]), float(coord["TCODIGO_Y"]), pedido.codigo)

        if pedido.numero_pedido:
            c.setFont("Helvetica", 9)
            c.drawString(float(coord["NPEDIDO_X"]), float(coord["NPEDIDO_Y"]), pedido.numero_pedido)

        for idx, linea in enumerate(pagina_lineas):
            y = float(coord["LINEA_INICIAL_Y"]) - (idx * float(coord["SALTO_LINEA"]))

            c.setFont("Helvetica-Bold", 7.35)
            c.drawString(float(coord["ARTICULO_X"]), y, linea.articulo or "")

            c.setFont("Helvetica-Bold", 7.35)
            c.drawString(float(coord["BULTOS_X"]), y, linea.bultos or "")

            if linea.precio:
                c.setFont("Helvetica-Bold", 7.15)
                c.drawString(float(coord["PRECIO_X"]), y, linea.precio)

        obs_coords = [
            ("OBS_1_X", "OBS_1_Y"),
            ("OBS_2_X", "OBS_2_Y"),
            ("OBS_3_X", "OBS_3_Y"),
        ]

        c.setFont("Helvetica-Bold", 7.8)
        for obs, keys in zip(observaciones_pagina, obs_coords):
            x_key, y_key = keys
            c.drawString(float(coord[x_key]), float(coord[y_key]), obs)

        if pedido.fecha_entrega:
            c.setFont("Helvetica-Bold", 8.5)
            c.drawString(
                float(coord["FECHA_ENTREGA_X"]),
                float(coord["FECHA_ENTREGA_Y"]),
                pedido.fecha_entrega
            )

        c.setFont("Helvetica", 7.8)
        c.drawString(
            float(coord["REGISTRO_X"]),
            float(coord["REGISTRO_Y"]),
            pedido.registro
        )

        c.save()

        plantilla_reader = PdfReader(str(PLANTILLA_PATH))
        overlay_reader = PdfReader(str(overlay_path))

        base_page = plantilla_reader.pages[0]
        base_page.merge_page(overlay_reader.pages[0])
        writer.add_page(base_page)

        overlay_path.unlink(missing_ok=True)

    with open(output_path, "wb") as f:
        writer.write(f)


@app.get("/health")
def health():
    return {
        "ok": True,
        "plantilla": PLANTILLA_PATH.exists(),
        "coordenadas": COORD_PATH.exists()
    }


@app.post("/generar-pdf")
def generar_pdf(pedido: PedidoPDF):
    legacy_gate()
    filename = f"pedido_{uuid4().hex}.pdf"
    output_path = OUTPUT_DIR / filename

    generar_pdf_archivo(pedido, output_path)

    return FileResponse(
        path=str(output_path),
        media_type="application/pdf",
        filename=filename
    )


@app.post("/generar-pdf-link")
def generar_pdf_link(pedido: PedidoPDF):
    legacy_gate()
    filename = f"pedido_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}.pdf"
    output_path = OUTPUT_DIR / filename

    generar_pdf_archivo(pedido, output_path)

    return JSONResponse({
        "ok": True,
        "filename": filename,
        "download_url": f"{BASE_URL}/descargar/{filename}"
    })

@app.post("/generar-lote-pdf-link")
def generar_lote_pdf_link(lote_pdf: LotePDF):
    legacy_gate()

    if not lote_pdf.pedidos:
        raise HTTPException(
            status_code=400,
            detail="Lote sin pedidos"
        )

    writer_final = PdfWriter()

    for pedido in lote_pdf.pedidos:

        tmp_file = tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".pdf"
        )

        tmp_path = Path(tmp_file.name)
        tmp_file.close()

        generar_pdf_archivo(
            pedido,
            tmp_path
        )

        reader = PdfReader(str(tmp_path))

        for page in reader.pages:
            writer_final.add_page(page)

        tmp_path.unlink(missing_ok=True)

    filename = (
        f"lote_"
        f"{lote_pdf.lote}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
        f"{uuid4().hex[:8]}.pdf"
    )

    filename = (
        filename
        .replace("/", "-")
        .replace("\\", "-")
        .replace(":", "-")
    )

    output_path = OUTPUT_DIR / filename

    with open(output_path, "wb") as f:
        writer_final.write(f)

    return JSONResponse({
        "ok": True,
        "filename": filename,
        "download_url": f"{BASE_URL}/descargar/{filename}",
        "total_pedidos": len(lote_pdf.pedidos)
    })
@app.get("/descargar/{filename}")
def descargar(filename: str):
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.endswith(".pdf"):
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    if re.fullmatch(r'[a-f0-9]{48}\.pdf',safe_name) and (CENTRAL_ROOT/(safe_name+'.xz')).is_file():
        data=central_renderer().read(safe_name[:-4])
        return Response(data,media_type='application/pdf',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(safe_name)})
    durable = CENTRAL_ROOT / safe_name
    file_path = durable if durable.is_file() else OUTPUT_DIR / safe_name

    if not file_path.exists():
        archive = CENTRAL_ROOT.parent / 'historico.tar.xz'
        if archive.is_file():
            with tarfile.open(archive, 'r:xz') as t:
                try: member = t.getmember(safe_name)
                except KeyError: member = None
                if member and member.isfile() and member.size <= 60*1024*1024:
                    f = t.extractfile(member)
                    if f is not None:
                        return Response(f.read(), media_type='application/pdf', headers={'Content-Disposition': "attachment; filename*=UTF-8''"+quote(safe_name)})
        raise HTTPException(status_code=404, detail="Archivo no encontrado")

    return FileResponse(
        path=str(file_path),
        media_type="application/pdf",
        filename=safe_name
    )


@app.get("/central/health")
def central_health(authorization: Optional[str] = Header(default=None)):
    central_auth(authorization)
    central_renderer()
    return {"ok": True, "plantilla": PLANTILLA_PATH.is_file(), "coordenadas": COORD_PATH.is_file(), "persistente": True, "central_obligatoria": CENTRAL_REQUIRED}

@app.get("/central/emision/{key}")
def central_status(key: str, authorization: Optional[str] = Header(default=None)):
    central_auth(authorization)
    if not re.fullmatch(r"[a-f0-9]{48}", key):
        raise HTTPException(status_code=400, detail="Clave inválida")
    return central_renderer().consultar(key)

@app.post("/central/emision/{key}")
def central_emit(key: str, pedido: PedidoPDF, authorization: Optional[str] = Header(default=None)):
    central_auth(authorization)
    if not re.fullmatch(r"[a-f0-9]{48}", key):
        raise HTTPException(status_code=400, detail="Clave inválida")
    # Plantilla y coordenadas oficiales: la ausencia de fecha se representa sin tinta.
    try:
        return central_renderer().emitir(key, pedido.model_dump(), lambda p, path: generar_pdf_archivo(PedidoPDF(**p), path))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="Reserva o PDF oficial no verificable") from exc

@app.on_event('startup')
def restore_historical():
    if not CENTRAL_REQUIRED:return
    central_renderer()
    root=CENTRAL_ROOT.parent; target=root/'historico.tar.xz'
    expected=os.getenv('BOLADO_HISTORICO_SHA256','')
    if not re.fullmatch('[a-f0-9]{64}',expected):raise RuntimeError('Falta huella de histórico')
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest()==expected:return
    secret=os.getenv('BOLADO_RENDER_SECRET','')
    if len(secret)<48:raise RuntimeError('Falta acceso de servicio')
    req=urllib.request.Request('https://bolado-360.onrender.com/interno/migracion84',headers={'Authorization':'Bearer '+secret})
    tmp=root/'historico.tar.xz.partial'
    with urllib.request.urlopen(req,timeout=60) as res, open(tmp,'wb') as f:
        shutil.copyfileobj(res,f);f.flush();os.fsync(f.fileno())
    if hashlib.sha256(tmp.read_bytes()).hexdigest()!=expected:raise RuntimeError('Histórico no coincide con copia verificada')
    with tarfile.open(tmp,'r:xz') as tar:
        members=tar.getmembers()
        if not members or any(not x.isfile() or Path(x.name).name!=x.name or not x.name.endswith('.pdf') for x in members):raise RuntimeError('Archivo de histórico no válido')
    os.replace(tmp,target)

class LoteCentral(BaseModel):
    archivos: List[str]

@app.post('/central/lote')
def central_lot(data:LoteCentral, authorization: Optional[str] = Header(default=None)):
    central_auth(authorization)
    if not 1<=len(data.archivos)<=20 or len(set(data.archivos))!=len(data.archivos):
        raise HTTPException(400,'Lote inválido o repetido')
    renderer=central_renderer()
    for name in data.archivos:
        if name!=Path(name).name or not name.endswith('.pdf'):raise HTTPException(400,'Archivo inválido')
    # El lote es una agrupación de archivos ya existentes, no una emisión nueva.
    key=hashlib.sha256(json.dumps(['lote',data.archivos],ensure_ascii=False).encode()).hexdigest()[:48]
    def merge(payload,path):
        import io
        writer=PdfWriter()
        opened=[]
        for name in payload['archivos']:
            source=CENTRAL_ROOT/name
            if re.fullmatch(r'[a-f0-9]{48}\.pdf',name) and (CENTRAL_ROOT/(name+'.xz')).is_file():raw=renderer.read(name[:-4])
            elif source.is_file():raw=source.read_bytes()
            else:
                with tarfile.open(CENTRAL_ROOT.parent/'historico.tar.xz','r:xz') as tar:
                    member=tar.getmember(name)
                    if not member.isfile() or member.size>60*1024*1024:raise ValueError('Histórico inválido')
                    raw=tar.extractfile(member).read()
            stream=io.BytesIO(raw);opened.append(stream)
            for page in PdfReader(stream).pages:writer.add_page(page)
        with open(path,'wb') as f:writer.write(f)
    result=renderer.emitir(key,data.model_dump(),merge)
    if result.get('estado')=='GENERADO':
        result['download_url']=BASE_URL+'/descargar/'+result['filename'];result['total_pedidos']=len(data.archivos)
    return result
