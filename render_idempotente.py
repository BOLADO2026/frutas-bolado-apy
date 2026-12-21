"""Adaptador aislado para el generador oficial existente, sin cambiar su geometría.
Requiere almacenamiento persistente. El endpoint de producción deberá autenticar
al servicio central antes de llamar a emitir/consultar y desactivar rutas de bypass.
"""
import hashlib,json,os,re,sqlite3,tempfile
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
    def resultado(self,q,k):
        path=self.path(k);row=q.execute('SELECT estado FROM emision WHERE k=?',(k,)).fetchone()
        if row is None:return {'estado':'NO LOCALIZADO'}
        if path.is_file():
            data=path.read_bytes()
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
            fd,tmp=tempfile.mkstemp(suffix='.tmp',dir=self.root);os.close(fd)
            try:
                render(payload,Path(tmp))
                with open(tmp,'rb') as f:
                    data=f.read()
                    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:raise ValueError('PDF inválido')
                    os.fsync(f.fileno())
                os.replace(tmp,path)
                fd=os.open(self.root,os.O_DIRECTORY)
                try:os.fsync(fd)
                finally:os.close(fd)
                return self.resultado(q,k)
            finally:Path(tmp).unlink(missing_ok=True)
