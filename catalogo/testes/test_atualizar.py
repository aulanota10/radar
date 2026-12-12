"""Testes da manutenção do catálogo (rotina sem agente e passo aplicar).

Rodar: python3 -m unittest discover -s catalogo/testes -v
"""
import copy, json, os, sys, tempfile, unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import atualizar_catalogo as A  # noqa: E402
from catalogo import Catalogo  # noqa: E402


def vigia_com(nomes_grad, nomes_pos=()):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "extracoes", "teste-01-2026"))
    cam = {"graduacao": [{"nome": n, "escala": "curso"} for n in nomes_grad],
           "exigencias": [{"niveis": ["doutorado"], "areas": [{"nome": n, "escala": "curso"} for n in nomes_pos]}]}
    c = {"vagas": [{"codigo": "1", "area_conhecimento": "Teste", "requisito_interpretado": {"caminhos": [cam]}}]}
    json.dump(c, open(os.path.join(d, "extracoes", "teste-01-2026", "concurso-teste.json"), "w"))
    return d


class Rotina(unittest.TestCase):
    def test_variacao_nao_fica_pendente(self):
        cat = Catalogo.carregar()
        v = vigia_com(["Rede de Computadores", "Agronegócio", "Licenciatura em Quimica"], ["ENGENHARIA IV", "Ciência da Saúde"])
        self.assertEqual(A.pendentes(cat, v), [])

    def test_nome_novo_fica_pendente_e_o_arquivo_so_muda_quando_a_lista_muda(self):
        cat = Catalogo.carregar()
        v = vigia_com(["Curso Inventado de Zziologia"])
        saida = os.path.join(tempfile.mkdtemp(), "pendentes.json")
        nomes, mudou = A.rotina(cat, v, saida)
        self.assertEqual([n["chave"] for n in nomes], ["curso inventado de zziologia"])
        self.assertTrue(mudou)
        self.assertFalse(A.rotina(cat, v, saida)[1])
        self.assertEqual(json.load(open(saida, encoding="utf-8"))["nomes"][0]["vagas"], ["teste-01-2026 1"])

    def test_pendentes_do_repositorio_sao_lista_valida(self):
        d = json.load(open(A.PENDENTES, encoding="utf-8"))
        self.assertIsInstance(d["nomes"], list)


class Aplicar(unittest.TestCase):
    def setUp(self):
        self.cat = Catalogo(copy.deepcopy(Catalogo.carregar().dados))

    def item(self, **kw):
        base = {"chave": "zziologia aplicada", "tipos": ["pos"], "formacao": "Zziologia Aplicada", "tipo_nome": "area_pos",
                "grande_area": "CIÊNCIAS HUMANAS", "area_avaliacao": "Educação", "areas_alternativas": [],
                "confianca": "alta", "obs": None}
        return dict(base, **kw)

    def test_area_por_leitura_nao_entra_com_confianca_alta(self):
        A.aplicar(self.cat, [self.item()], "2027-01-01")
        f = self.cat.formacoes["Zziologia Aplicada"]
        self.assertEqual((f["fonte_area"], f["confianca"], f["confianca_leitura"]), ("leitura", "media", "alta"))

    def test_area_confirmada_pela_tabela_do_cnpq_mantem_a_confianca(self):
        self.assertNotIn("Enzimologia", self.cat.formacoes)
        A.aplicar(self.cat, [self.item(chave="enzimologia", formacao="Enzimologia", grande_area="CIÊNCIAS BIOLÓGICAS",
                                       area_avaliacao="Ciências Biológicas II")], "2027-01-01")
        f = self.cat.formacoes["Enzimologia"]
        self.assertEqual((f["fonte_area"], f["confianca"]), ("tabela do CNPq (grande área)", "alta"))
        self.assertEqual(f["area_cnpq"][-1], "ciencias biologicas")

    def test_plural_de_formacao_existente_vira_sinonimo(self):
        n = len(self.cat.formacoes)
        rel = A.aplicar(self.cat, [self.item(chave="quimicas industriais zz", formacao="Químicas Industriais",
                                             grande_area="CIÊNCIAS EXATAS E DA TERRA", area_avaliacao="Química")], "2027-01-01")
        self.assertEqual(len(self.cat.formacoes), n)
        self.assertEqual(rel["sinonimos"], [("quimicas industriais zz", "Química Industrial")])

    def test_area_inventada_e_rejeitada(self):
        rel = A.aplicar(self.cat, [self.item(area_avaliacao="Zziologia")], "2027-01-01")
        self.assertEqual(len(rel["rejeitados"]), 1)
        self.assertNotIn("Zziologia Aplicada", self.cat.formacoes)


if __name__ == "__main__":
    unittest.main()
