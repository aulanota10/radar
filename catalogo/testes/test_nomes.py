"""Testes da leitura de nomes (12/12/2026): chave larga, nomes próximos e nomes que o
catálogo não sabe ler. Usam o catálogo real.

Rodar: python3 -m unittest discover -s catalogo/testes -v
"""
import os, sys, unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import casamento as C  # noqa: E402
from catalogo import chave, chave_larga  # noqa: E402
from test_casamento import grad, exig, vaga, perfil, area  # noqa: E402

cat = C.Catalogo.carregar()


def nivel(v, p):
    return C.NOME_NIVEL[C.avaliar_vaga(cat, v, p)[0].nivel]


class ChaveLarga(unittest.TestCase):
    def test_variacoes_levam_ao_mesmo_nome(self):
        casos = [("Rede de Computadores", "Redes de Computadores"),
                 ("Agronegócio", "Agronegócios"),
                 ("Ciências da Computação", "Ciência da Computação"),
                 ("Sistema de Informação", "Sistemas de Informação"),
                 ("Eng. Civil", "Engenharia Civil"),
                 ("Lic. em Matemática", "Matemática"),
                 ("Mestrado em Química", "Química"),
                 ("Programa de Pós-Graduação em Educação", "Educação"),
                 ("Física (Licenciatura)", "Física"),
                 ("Engenharia de Redes de Comunicação", "Engenharia de Redes de Comunicações"),
                 ("Curso Superior de Tecnologia em Análise e Desenvolvimento de Sistema",
                  "Análise e Desenvolvimento de Sistemas"),
                 ("ENGENHARIA  MECANICA", "Engenharia Mecânica")]
        for grafia, canonico in casos:
            self.assertEqual(cat.nome_canonico(grafia), canonico, grafia)

    def test_nao_junta_nomes_diferentes(self):
        pares = [("Química", "Engenharia Química"), ("Medicina", "Medicina Veterinária"),
                 ("Educação", "Educação Física"), ("Física", "Física Médica"),
                 ("Engenharia Elétrica", "Engenharia Eletrônica"), ("História", "História da Arte"),
                 ("Letras", "Letras Libras"), ("Computação", "Ciência da Computação"),
                 ("Energias Renováveis", "Engenharia de Energias Renováveis"),
                 ("Produção Publicitária", "Publicidade e Propaganda")]
        for a, b in pares:
            ca, cb = cat.nome_canonico(a), cat.nome_canonico(b)
            self.assertTrue(ca and cb, (a, b))
            self.assertNotEqual(ca, cb, (a, b))

    def test_letra_trocada_e_ordem_nao_casam(self):
        # a chave larga não corrige erro de digitação nem ordem de palavras
        self.assertIsNone(cat.nome_canonico("Engenharia Cvil"))
        self.assertNotEqual(chave_larga("Engenharia Civil"), chave_larga("Civil Engenharia"))

    def test_chave_exata_vem_antes(self):
        # nenhum sinônimo do catálogo muda de formação por causa da chave larga
        for k, nome in cat.sinonimos.items():
            self.assertEqual(cat.nome_canonico(k), nome, k)

    def test_chave_larga_ambigua_nao_resolve(self):
        # só "Ciência" e "Ciências" dobram para a mesma chave; cada uma segue pela chave exata
        self.assertEqual(sorted(cat.largas_ambiguas), ["ciencia"])
        self.assertEqual(cat.nome_canonico("Ciência"), "Ciência")
        self.assertEqual(cat.nome_canonico("Ciências"), "Ciências")
        self.assertNotIn("ciencia", cat._largas)

    def test_area_e_grande_area_no_singular(self):
        self.assertEqual(cat.area_avaliacao_exata("ENGENHARIA IV"), "Engenharias IV")
        self.assertEqual(cat.grande_area_de("Ciência da Saúde"), "CIÊNCIAS DA SAÚDE")

    def test_catalogo_sem_duplicata_por_plural(self):
        # duas formações que só diferem por plural ou de/da/do devem ser uma só, com sinônimo
        alvos = {}
        for n in cat.formacoes:
            alvos.setdefault(chave_larga(n), set()).add(n)
        dup = {k: sorted(v) for k, v in alvos.items() if len(v) > 1}
        self.assertEqual(dup, {"ciencia": ["Ciência", "Ciências"]})


class Casamento(unittest.TestCase):
    def test_grafia_do_edital_no_singular(self):
        # IFSP 183, vaga 22: "Rede de Computadores" tem de servir ao tecnólogo em Redes
        v = vaga(([grad("Rede de Computadores", "tecnologo")], []))
        self.assertEqual(nivel(v, perfil([("Redes de Computadores", "tecnologo")])), "pode_servir")

    def test_grafia_do_aluno(self):
        v = vaga(([grad("Agronegócio")], [exig(["mestrado"], "Agronegócios")]))
        p = perfil([("Tecnologia em Agronegócios", "tecnologo")],
                   [{"nivel": "mestrado", "programa": "Mestrado em Agronegócio", "concluida": True}])
        self.assertEqual(nivel(v, p), "pode_servir")

    def test_area_de_avaliacao_no_singular(self):
        v = vaga(("qualquer", [exig(["doutorado"], area("ENGENHARIA IV", escala="area_capes"))]))
        p = perfil([("Engenharia Elétrica", "bacharelado")],
                   [{"nivel": "doutorado", "programa": "Engenharia Biomédica", "area_capes": "Engenharias IV", "concluida": True}])
        self.assertEqual(nivel(v, p), "pode_servir")

    def test_nomes_proximos_dependem_da_banca(self):
        v = vaga(([grad("Produção Publicitária")], []))
        self.assertEqual(nivel(v, perfil([("Publicidade e Propaganda", "bacharelado")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Produção Publicitária", "tecnologo")])), "pode_servir")
        self.assertEqual(nivel(v, perfil([("Química", "licenciatura")])), "nao_serve")
        v = vaga(("qualquer", [exig(["mestrado"], "Tecnologia Mineral")]))
        p = perfil([("Engenharia de Minas", "bacharelado")],
                   [{"nivel": "mestrado", "programa": "Engenharia Mineral", "concluida": True}])
        self.assertEqual(nivel(v, p), "depende_da_banca")

    def test_proximo_respeita_o_grau(self):
        v = vaga(([grad("Engenharia de Energias Renováveis", "bacharelado")], []))
        self.assertEqual(nivel(v, perfil([("Energias Renováveis", "tecnologo")])), "nao_serve")

    def test_nome_que_o_catalogo_nao_le_nunca_e_nao_serve(self):
        v = vaga(([grad("Curso Inventado de Zziologia")], []))
        self.assertEqual(nivel(v, perfil([("Química", "licenciatura")])), "depende_da_banca")
        v = vaga(([grad("Química")], [exig(["doutorado"], "Programa Inventado de Zziologia")]))
        doutor = [{"nivel": "doutorado", "programa": "Química", "concluida": True}]
        self.assertEqual(nivel(v, perfil([("Química", "licenciatura")], doutor)), "depende_da_banca")
        # a parte que o catálogo sabe ler continua valendo: graduação errada ou titulação menor
        self.assertEqual(nivel(v, perfil([("História", "licenciatura")], doutor)), "nao_serve")
        mestre = [{"nivel": "mestrado", "programa": "Química", "concluida": True}]
        self.assertEqual(nivel(v, perfil([("Química", "licenciatura")], mestre)), "nao_serve")

    def test_nome_desconhecido_nao_vira_pode_servir(self):
        v = vaga(([grad("Curso Inventado de Zziologia"), grad("Química")], []))
        self.assertEqual(nivel(v, perfil([("Química", "licenciatura")])), "pode_servir")
        self.assertEqual(nivel(v, perfil([("História", "licenciatura")])), "depende_da_banca")

    def test_incerto_listado_vale_depende(self):
        nome = "Ensino Superior com ênfase em Inteligência Artificial"
        self.assertIn(chave(nome), cat.incertos)
        v = vaga(([grad("Ciência da Computação"), grad(nome)], []))
        r = C.avaliar_vaga(cat, v, perfil([("Pedagogia", "licenciatura")]))[0]
        self.assertEqual(C.NOME_NIVEL[r.nivel], "depende_da_banca")
        self.assertIn("ênfase", r.motivos[0])
        self.assertEqual(nivel(v, perfil([("Ciência da Computação", "bacharelado")])), "pode_servir")

    def test_categoria_vale_so_para_quem_e_da_area(self):
        # decisão de 12/12/2026: categoria de cursos não é "depende" para todo mundo
        v = vaga(([grad("Ciência da Computação"), grad("Tecnólogos no eixo Informação e Comunicação")], []))
        self.assertEqual(nivel(v, perfil([("Redes de Computadores", "tecnologo")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Análise e Desenvolvimento de Sistemas", "tecnologo")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Pedagogia", "licenciatura")])), "nao_serve")
        self.assertEqual(nivel(v, perfil([("Gestão Ambiental", "tecnologo")])), "nao_serve")
        self.assertEqual(nivel(v, perfil([("Sistemas de Informação", "bacharelado")])), "nao_serve")  # não é tecnólogo
        self.assertEqual(nivel(v, perfil([("Ciência da Computação", "bacharelado")])), "pode_servir")
        v = vaga(([grad("qualquer curso de Engenharia das Ciências Exatas", "bacharelado")], []))
        self.assertEqual(nivel(v, perfil([("Engenharia Civil", "bacharelado")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Matemática", "licenciatura")])), "nao_serve")
        v = vaga(([grad("Engenharia na Área de Computação")], []))
        self.assertEqual(nivel(v, perfil([("Engenharia de Software", "bacharelado")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("História", "licenciatura")])), "nao_serve")

    def test_categorias_usam_areas_do_catalogo(self):
        for k, c in cat.categorias.items():
            self.assertEqual(k, chave(k))
            self.assertFalse(k in cat.incertos)
            for a in c.get("areas") or []:
                self.assertIn(a, cat.areas)
            if c.get("grande_area"):
                self.assertIn(c["grande_area"], cat.grandes_areas)

    def test_incertos_e_proximos_existem_no_catalogo(self):
        for a, bs in cat.proximos.items():
            self.assertIn(a, cat.formacoes)
            for b in bs:
                self.assertIn(b, cat.formacoes)
                self.assertNotEqual(a, b)
        for k in cat.incertos:
            self.assertEqual(k, chave(k))


if __name__ == "__main__":
    unittest.main()
