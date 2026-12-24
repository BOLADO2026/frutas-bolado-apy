"""Marcaje de compra validado el 22/12/2026; catálogo verificado y equivalencias explícitas INC-049."""
import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

from reportlab.pdfbase.pdfmetrics import stringWidth

MASTER_PATH = Path(os.environ.get('BOLADO_MARCAJES_MASTER', str(Path(__file__).with_name('merca_marcajes_dev.json'))))
MASTER_SHA = '8bff43c03ab2bce820e71097d21f1ad83569d1cb87c655c1b6b2dd3d27f6c20b'
_RAW = MASTER_PATH.read_bytes()
if hashlib.sha256(_RAW).hexdigest() != MASTER_SHA:
    raise RuntimeError('Maestro de marcajes DEV no verificado; no modificar clasificación')
MASTER = json.loads(_RAW)
CLASSES = {'MADRID', 'REVISAR', 'TEMPORADA', 'NO PEDIR'}
COLORS = {'MADRID': (0,0,0), 'REVISAR': (0.85,0,0), 'TEMPORADA': (0,0.25,0.85)}
FONT = 'Helvetica-Bold'
NAME_SIZE = 7.35
LABEL_SIZE = 8.5
DOT_RADIUS = 3.3
GAP = 3.0
ARTICLE_WIDTH = 228.0
SUFFIX = re.compile(r'\s*(?:[●⬤•]\s*)?\((?:MADRID|REVISAR STOCK\s*/\s*COMPRA|REVISAR STOCK(?: O COMPRA)?|REVISAR|SEG[ÚU]N TEMPORADA|TEMPORADA)\)\s*$', re.I)

def normalize(text):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFD',text.casefold()) if unicodedata.category(c)!='Mn').split())

def strip_mark(text):
    text = text.strip()
    while SUFFIX.search(text):
        text = SUFFIX.sub('', text).rstrip()
    return text

LOOKUP = {normalize(k): v for k,v in MASTER.items()}
if len(LOOKUP)!=len(MASTER) or set(LOOKUP.values())-CLASSES:
    raise RuntimeError('Listado maestro de marcajes inválido o anterior al 22/12/2026: configurar BOLADO_MARCAJES_MASTER con el catálogo validado')

# Equivalencias de nomenclatura, no modificaciones de clasificación.
ALIASES = {}
def register(target, *variants):
    if target not in MASTER: raise RuntimeError(f'Destino inexistente: {target}')
    for variant in variants:
        k=normalize(variant)
        if k in LOOKUP and k != normalize(target): raise RuntimeError(f'Colisión maestro: {variant}')
        if k in ALIASES and ALIASES[k]!=target: raise RuntimeError(f'Alias ambiguo: {variant}')
        ALIASES[k]=target

register('ARÁNDANO BANDEJA','BANDEJA ARANDANO','BANDEJA DE ARÁNDANOS','ARÁNDANOS BANDEJA','ARANDANO EN BANDEJA','BANDEJA DE ARÁNDANO')
register('ARÁNDANO DE 1 KILO','ARÁNDANO 1 KG','ARÁNDANO 1KG','ARÁNDANOS 1 KILO')
register('FRAMBUESA','FRAMBUESAS FRESCAS','FRAMBUESA FRESCA','FRAMBUESAS')
register('MORA','MORAS FRESCAS','MORA FRESCA','MORAS')
register('MEZCLUM CORCHO','MEZCLUM HERBAL MIX CORCHO 1KG','MEZCLUM HERBAL MIX CORCHO','MEZCLUM CORCHO 1 KG','MEZCLUM CORCHO 1KG')
register('ROMERO','ROMERO FRESCO MANOJO','ROMERO FRESCO','ROMERO EN MANOJO','ROMERO MANOJO')
register('TOMILLO','TOMILLO FRESCO','TOMILLO FRESCO MANOJO','TOMILLO EN MANOJO')
register('SETA SHIITAKE','SETA SHITAKE','SHIITAKE','SETAS SHIITAKE')
register('CHAMPIÑÓN PORTOBELLO','CHAMPIÑÓN ENTERO PORTOBELLO 1K','CHAMPIÑÓN ENTERO PORTOBELLO 1 KG','CHAMPIÑONES PORTOBELLO')
register('CANÓNIGO','CANONIGOS BOLSA 100G','CANÓNIGOS','CANONIGOS BOLSA 100 G')
register('GERMINADO GUISANTE','MICROGARDEN GUISANTE GERMINARTE','GERMINADO DE GUISANTES','GERMINADOS DE GUISANTES')
for target in MASTER:
    if target.startswith('GERMINADO ') and not target.endswith(' GRANEL'):
        species=target.removeprefix('GERMINADO ')
        register(target,'GERMINADO DE '+species,'GERMINADOS DE '+species)
NAMES={normalize(k):k for k in MASTER}
def resolve(article):
    base=strip_mark(article).rstrip('* ').strip()
    candidates=[base]
    code,sep,name=base.partition(' - ')
    if sep and re.fullmatch(r'[A-Z0-9/#._-]{1,30}',code):candidates.append(name)
    for value in candidates:
        key=normalize(value)
        if key in NAMES:return NAMES[key],LOOKUP[key],'exacta'
        if key in ALIASES:
            target=ALIASES[key]
            return target,MASTER[target],'equivalencia'
    return base,None,'sin_correspondencia'

def classification(article):
    return resolve(article)[1]

def ambiguous(article):
    key = normalize(strip_mark(article).rstrip('* ').strip())
    return bool(key and classification(article) is None and any(k.startswith(key+' ') or key.startswith(k+' ') for k in LOOKUP))

def mark(article):
    base = strip_mark(article)
    tag = classification(base)
    return base + ' ● (' + tag + ')' if tag in COLORS else base

def layout(article, width=ARTICLE_WIDTH):
    base=strip_mark(article)
    tag=classification(base)
    name_width=stringWidth(base,FONT,NAME_SIZE)
    suffix_width=0
    if tag in COLORS:
        suffix_width=GAP+2*DOT_RADIUS+GAP+stringWidth('('+tag+')',FONT,LABEL_SIZE)
    if name_width+suffix_width>width:
        raise ValueError('artículo y marcaje no caben en la misma línea de la plantilla; revisar sin truncar')
    return base,tag,name_width

def draw_article(c,x,y,article,width=ARTICLE_WIDTH):
    base,tag,name_width=layout(article,width)
    c.saveState()
    c.setFillColorRGB(0,0,0)
    c.setFont(FONT,NAME_SIZE)
    c.drawString(x,y,base)
    if tag in COLORS:
        r,g,b=COLORS[tag]
        c.setFillColorRGB(r,g,b)
        c.setStrokeColorRGB(r,g,b)
        dot_x=x+name_width+GAP+DOT_RADIUS
        c.circle(dot_x,y+LABEL_SIZE*0.34,DOT_RADIUS,stroke=0,fill=1)
        label_x=dot_x+DOT_RADIUS+GAP
        label='('+tag+')'
        c.setFont(FONT,LABEL_SIZE)
        c.drawString(label_x,y,label)
        if tag=='MADRID':
            c.setLineWidth(0.65)
            c.line(label_x,y-1.1,label_x+stringWidth(label,FONT,LABEL_SIZE),y-1.1)
    c.restoreState()
