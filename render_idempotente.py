"""Adaptador aislado para el generador oficial existente, sin cambiar su geometría.
Requiere almacenamiento persistente. El endpoint de producción deberá autenticar
al servicio central antes de llamar a emitir/consultar y desactivar rutas de bypass.
"""
import hashlib,json,os,re,sqlite3,tempfile,lzma,shutil
from pathlib import Path
from contextlib import contextmanager

class Renderer:
    def __init__(self,root):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        with self.db() as q:q.execute('CREATE TABLE IF NOT EXISTS emision(k TEXT PRIMARY KEY, payload_sha TEXT NOT NULL, estado TEXT NOT NULL)')
    @contextmanager
    def db(self):
        q=sqlite3.connect(self.root/'renderer.db',timeout=40)
        q.execute('PRAGMA synchronous=FULL')
        try:
            with q:yield q
        finally:q.close()
    def path(self,k):
        if not re.fullmatch('[a-f0-9]{48}',k):raise ValueError('Clave no válida')
        return self.root/(k+'.pdf')
    def compressed(self,k):return self.path(k).with_suffix(".pdf.xz")
    def read(self,k):
        path=self.path(k);compressed=self.compressed(k)
        if compressed.is_file():
            with lzma.open(compressed,"rb") as f:
                data=f.read(64*1024*1024+1)
            if len(data)>64*1024*1024:raise ValueError("PDF excede límite seguro")
            return data
        return path.read_bytes()
    def resultado(self,q,k):
        path=self.path(k);row=q.execute('SELECT estado FROM emision WHERE k=?',(k,)).fetchone()
        if row is None:return {'estado':'NO LOCALIZADO'}
        if path.is_file() or self.compressed(k).is_file():
            data=self.read(k)
            if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:raise ValueError('Archivo no verificable')
            q.execute("UPDATE emision SET estado='GENERADO' WHERE k=?",(k,))
            return {'estado':'GENERADO','filename':path.name,'sha256':hashlib.sha256(data).hexdigest()}
        return {'estado':'RESULTADO INCIERTO'}
    def consultar(self,k):
        with self.db() as q:
            q.execute('BEGIN IMMEDIATE');return self.resultado(q,k)
    def emitir(self,k,payload,render):
        path=self.path(k);h=hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        # La reserva se confirma antes de aceptar una operación con efectos.
        with self.db() as q:
            q.execute('BEGIN IMMEDIATE')
            row=q.execute('SELECT payload_sha FROM emision WHERE k=?',(k,)).fetchone()
            if row:
                if row[0]!=h:raise ValueError('Clave reutilizada con datos diferentes')
                return self.resultado(q,k)
            q.execute("INSERT INTO emision VALUES(?,?,'RESERVADO')",(k,h))
        with self.db() as q:
            q.execute('BEGIN IMMEDIATE')
            # Único proceso que creó la reserva; el resto consulta, no renderiza.
            if shutil.disk_usage(self.root).free<80*1024*1024:raise ValueError("Espacio persistente insuficiente")
            fd,tmp=tempfile.mkstemp(suffix='.tmp',dir=self.root);os.close(fd)
            try:
                render(payload,Path(tmp))
                with open(tmp,'rb') as f:
                    data=f.read()
                    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:raise ValueError('PDF inválido')
                    os.fsync(f.fileno())
                # Archivo comprimido sin pérdida, con comprobación byte a byte.
                # La URL y los bytes del PDF servido siguen siendo los originales.
                cp=Path(tmp+'.xz')
                try:
                    with lzma.open(cp,'wb',preset=3) as out:out.write(data)
                    with lzma.open(cp,'rb') as f:
                        if f.read()!=data:raise ValueError('Compresión no verificable')
                    with open(cp,'rb') as f:os.fsync(f.fileno())
                    os.replace(cp,self.compressed(k))
                finally:cp.unlink(missing_ok=True)
                fd=os.open(self.root,os.O_DIRECTORY)
                try:os.fsync(fd)
                finally:os.close(fd)
                return self.resultado(q,k)
            finally:Path(tmp).unlink(missing_ok=True)
