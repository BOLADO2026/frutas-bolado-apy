import unittest
import marcajes86 as m
class Equivalencias(unittest.TestCase):
    def test_maestro_intacto(self):
        self.assertEqual(len(m.MASTER),216)
        for name,cls in m.MASTER.items():self.assertEqual(m.resolve(name),(name,cls,'exacta'))
    def test_variantes(self):
        for original,canon in {
            'BANDEJA ARANDANO':'ARÁNDANO BANDEJA','FRAMBUESAS FRESCAS':'FRAMBUESA',
            'MEZCLUM HERBAL MIX CORCHO 1KG':'MEZCLUM CORCHO','MICROGARDEN GUISANTE GERMINARTE':'GERMINADO GUISANTE',
            'GERMINADO DE GUISANTE':'GERMINADO GUISANTE','MORAS FRESCAS':'MORA','ROMERO FRESCO MANOJO':'ROMERO',
            'TOMILLO FRESCO':'TOMILLO','SHIITAKE':'SETA SHIITAKE','CHAMPIÑÓN ENTERO PORTOBELLO 1K':'CHAMPIÑÓN PORTOBELLO',
            'CANONIGOS BOLSA 100G':'CANÓNIGO'}.items():
            self.assertEqual(m.resolve(original),(canon,m.MASTER[canon],'equivalencia'))
    def test_no_inferir(self):
        for name in ('ARANDANO','PIMIENTO DE PADRÓN','PIÑA GOLD GLAMOUR','MEZCLUM HERBAL MIX','ZANAHORIA 1K'):
            self.assertIsNone(m.classification(name))
        for name in ('ENSALADA MEZCLUM','MICRO MEZCLUM 1 KILO','CHAMPIÑÓN ENTERO BANDEJA'):
            self.assertEqual(m.classification(name),'NO PEDIR')
if __name__=='__main__':unittest.main()
