"""Only synthetic data and separate Docker mounts, network off."""
import os,hashlib,tarfile,io
from pathlib import Path
from reportlab.pdfgen import canvas
from unittest.mock import patch
import main
p=Path('/respaldo/historico.tar.xz')
raw=io.BytesIO();c=canvas.Canvas(raw);c.drawString(40,700,'FIXTURE HISTORICO');c.save()
blob=raw.getvalue()
with tarfile.open(p,'w:xz') as tar:
    item=tarfile.TarInfo('fixture.pdf');item.size=len(blob);tar.addfile(item,io.BytesIO(blob))
target=Path('/datos/historico.tar.xz')
assert not target.exists()
os.environ.update(BOLADO_HISTORICO_INDEPENDIENTE='1',BOLADO_HISTORICO_BACKUP=str(p),BOLADO_HISTORICO_SHA256=hashlib.sha256(p.read_bytes()).hexdigest())
with patch.object(main.urllib.request,'urlopen',side_effect=AssertionError('No acceder al principal')):
    main.restore_historical()
    assert target.read_bytes()==p.read_bytes()
    os.environ.pop('BOLADO_HISTORICO_BACKUP')
    main.restore_historical();assert main.descargar('fixture.pdf').body==blob
    # New disk without backup: must fail closed instead of contacting principal.
    target.unlink()
    try:main.restore_historical()
    except RuntimeError as err:assert 'independiente' in str(err)
    else:raise AssertionError('Backup missing accepted')
    os.environ['BOLADO_HISTORICO_BACKUP']=str(p)
    os.environ['BOLADO_HISTORICO_SHA256']='0'*64
    try:main.restore_historical()
    except RuntimeError as err:assert 'copia verificada' in str(err)
    else:raise AssertionError('Invalid digest accepted')
    assert not target.exists()
print('PASS: recuperación histórica independiente, verificación SHA256, sin acceso al principal, fallo cerrado')
