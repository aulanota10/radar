"""Testes das regras do casamento, com vagas sintéticas e o catálogo real.

Rodar: python3 -m unittest discover -s catalogo/testes -v
"""
import os, sys, unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))

import casamento as C  # noqa: E402

cat = C.Catalogo.carregar()


def grad(nome, grau=None, escala="curso", habilitacao=None):
    return {"nome": nome, "grau": grau, "habilitacao": habilitacao, "escala": escala, "grafia_edital": None}


def exig(niveis, *areas, afins=False, tese=False):
    return {"niveis": niveis, "areas": [a if isinstance(a, dict) else area(a) for a in areas],
            "afins": afins, "tese_na_area": tese, "nota": None}


def area(nome, escala="curso", concentracao=None):
    return {"nome": nome, "concentracao": concentracao, "escala": escala, "area_do_concurso": False}


def vaga(*caminhos, ambiguo=False, nota=None):
    cams = []
    for g, e, *resto in caminhos:
        cams.append({"graduacao": g if isinstance(g, list) else [], "graduacao_qualquer": g == "qualquer",
                     "graduacao_afins": bool(resto and resto[0] == "afins"), "exigencias": e,
                     "outras_exigencias": []})
    return {"requisito_interpretado": {"caminhos": cams, "ambiguo": ambiguo, "nota": nota}}


def perfil(grads, pos=()):
    return {"graduacoes": [{"curso": c, "grau": g} for c, g in grads], "pos": list(pos)}


def pos(nivel, programa, area_capes=None, concluida=True, concentracao=None):
    return {"nivel": nivel, "programa": programa, "area_capes": area_capes,
            "concluida": concluida, "concentracao": concentracao}


def nivel(v, p):
    return C.NOME_NIVEL[C.avaliar_vaga(cat, v, p)[0].nivel]


class Graduacao(unittest.TestCase):
    def test_grafias_do_edital_valem_o_mesmo_curso(self):
        v = vaga(([grad("Licenciatura em Química")], []))
        self.assertEqual(nivel(v, perfil([("Química Licenciatura", None)])), "pode_servir")

    def test_grau_exigido(self):
        v = vaga(([grad("Química", "licenciatura")], []))
        self.assertEqual(nivel(v, perfil([("Química", "licenciatura")])), "pode_servir")
        self.assertEqual(nivel(v, perfil([("Química", "bacharelado")])), "nao_serve")
        self.assertEqual(nivel(v, perfil([("Química", None)])), "depende_da_banca")

    def test_qualquer_licenciatura(self):
        v = vaga(([grad(None, "licenciatura")], []))
        self.assertEqual(nivel(v, perfil([("História", "licenciatura")])), "pode_servir")
        self.assertEqual(nivel(v, perfil([("Direito", "bacharelado")])), "nao_serve")

    def test_qualquer_graduacao(self):
        v = vaga(("qualquer", []))
        self.assertEqual(nivel(v, perfil([("Direito", "bacharelado")])), "pode_servir")

    def test_mesmo_curso_nos_dois_graus_nao_restringe(self):
        v = vaga(([grad("Física", "licenciatura"), grad("Física", "bacharelado")], []))
        self.assertEqual(nivel(v, perfil([("Física", None)])), "pode_servir")

    def test_nome_do_candidato_mais_especifico(self):
        v = vaga(([grad("Letras", "licenciatura")], []))
        self.assertEqual(nivel(v, perfil([("Letras - Língua Portuguesa", "licenciatura")])), "pode_servir")
        v = vaga(([grad("Ciências", "licenciatura")], []))
        self.assertEqual(nivel(v, perfil([("Ciências Sociais", "licenciatura")])), "nao_serve")

    def test_grande_area_com_afins_depende(self):
        v = vaga(([grad("Ciências da Saúde", escala="grande_area_capes")], [], "afins"))
        self.assertEqual(nivel(v, perfil([("Enfermagem", "bacharelado")])), "depende_da_banca")

    def test_curso_diferente_nao_serve(self):
        v = vaga(([grad("Física")], []))
        self.assertEqual(nivel(v, perfil([("Química", None)])), "nao_serve")

    def test_grande_area_pelo_catalogo(self):
        v = vaga(([grad("Ciências da Saúde", escala="grande_area_capes")], []))
        self.assertEqual(nivel(v, perfil([("Enfermagem", "bacharelado")])), "pode_servir")
        self.assertEqual(nivel(v, perfil([("Direito", "bacharelado")])), "nao_serve")

    def test_graduacao_afim_depende(self):
        v = vaga(([grad("Ciência da Computação")], [], "afins"))
        self.assertEqual(nivel(v, perfil([("Sistemas de Informação", None)])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Matemática", None)])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Direito", None)])), "nao_serve")


class Pos(unittest.TestCase):
    P = [("Química", None)]

    def test_nome_igual(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Química")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Química")])), "pode_servir")

    def test_nivel_insuficiente(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Química")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("mestrado", "Química")])), "nao_serve")

    def test_titulo_superior_na_mesma_area(self):
        v = vaga(("qualquer", [exig(["mestrado"], "Química")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Química")])), "pode_servir")

    def test_superior_a_especializacao(self):
        v = vaga(("qualquer", [exig(["especializacao"], "Química")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("mestrado", "Química")])), "pode_servir")
        medica = vaga(([grad("Medicina")], [exig(["especializacao"], "Pediatria")]))
        self.assertEqual(nivel(medica, perfil([("Medicina", None)], [pos("mestrado", "Pediatria")])), "depende_da_banca")

    def test_doutorado_cobre_mestrado_e_doutorado_da_mesma_area(self):
        v = vaga(([grad("Música")], [exig(["mestrado"], "Música"), exig(["doutorado"], "Música")]))
        self.assertEqual(nivel(v, perfil([("Música", None)], [pos("doutorado", "Música")])), "pode_servir")

    def test_area_de_avaliacao_escrita_como_nome(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Artes")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Música", area_capes="Artes")])), "pode_servir")
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Música")])), "depende_da_banca")

    def test_subarea_do_cnpq_depende(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Agronomia")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Fitotecnia")])), "depende_da_banca")

    def test_area_irma_nao_serve(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Botânica", area("Botânica", "area_capes"))]))
        p = perfil(self.P, [pos("doutorado", "Ecologia", area_capes="Biodiversidade")])
        self.assertEqual(nivel(v, p), "nao_serve")

    def test_tese_em_tema_fora_da_area(self):
        e = dict(exig(["doutorado"], tese=True), nota="tese em Química do Solo")
        v = {"area_conhecimento": "Química do Solo",
             "requisito_interpretado": {"caminhos": [{"graduacao": [], "graduacao_qualquer": True, "graduacao_afins": False,
                                                      "exigencias": [e], "outras_exigencias": []}], "ambiguo": False, "nota": None}}
        r = lambda q: C.NOME_NIVEL[C.avaliar_vaga(cat, v, perfil(self.P, [q]))[0].nivel]
        self.assertEqual(r(pos("doutorado", "Música", area_capes="Artes")), "nao_serve")
        self.assertEqual(r(pos("doutorado", "Química", area_capes="Química")), "depende_da_banca")

    def test_titulo_academico_nao_supre_residencia(self):
        v = vaga(([grad("Medicina")], [exig(["residencia", "especializacao"], "Pediatria")]))
        p = perfil([("Medicina", None)], [pos("doutorado", "Pediatria")])
        self.assertEqual(nivel(v, p), "nao_serve")
        p = perfil([("Medicina", None)], [pos("residencia", "Pediatria")])
        self.assertEqual(nivel(v, p), "pode_servir")

    def test_cumulativas_exigem_titulos_diferentes(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Educação"), exig(["mestrado"], "Matemática")]))
        so_doutorado = perfil(self.P, [pos("doutorado", "Educação")])
        self.assertEqual(nivel(v, so_doutorado), "nao_serve")
        os_dois = perfil(self.P, [pos("doutorado", "Educação"), pos("mestrado", "Matemática")])
        self.assertEqual(nivel(v, os_dois), "pode_servir")

    def test_superior_nao_supre_cumulativa_de_outra_area(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Educação"), exig(["mestrado"], "Matemática")]))
        p = perfil(self.P, [pos("doutorado", "Educação"), pos("doutorado", "Física")])
        self.assertEqual(nivel(v, p), "nao_serve")

    def test_area_capes_declarada_e_deduzida(self):
        v = vaga(("qualquer", [exig(["doutorado"], area("Engenharias II", "area_capes"))]))
        declarada = perfil(self.P, [pos("doutorado", "Engenharia Química", area_capes="Engenharias II")])
        self.assertEqual(nivel(v, declarada), "pode_servir")
        deduzida = perfil(self.P, [pos("doutorado", "Engenharia Química")])
        self.assertEqual(nivel(v, deduzida), "depende_da_banca")
        outra = perfil(self.P, [pos("doutorado", "História", area_capes="História")])
        self.assertEqual(nivel(v, outra), "nao_serve")

    def test_grande_area(self):
        v = vaga(("qualquer", [exig(["mestrado"], area("Ciências da Saúde", "grande_area_capes"))]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("mestrado", "Nutrição", area_capes="Nutrição")])), "pode_servir")
        self.assertEqual(nivel(v, perfil(self.P, [pos("mestrado", "Nutrição")])), "pode_servir")
        self.assertEqual(nivel(v, perfil(self.P, [pos("mestrado", "História")])), "nao_serve")

    def test_concentracao(self):
        v = vaga(("qualquer", [exig(["doutorado"], area("Química", concentracao="Química Analítica"))]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Química", concentracao="Química Analítica")])), "pode_servir")
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Química")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Química", concentracao="Química Orgânica")])), "nao_serve")

    def test_afins_depende(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Química", afins=True)]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Química")])), "pode_servir")
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Físico-Química")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Direito", "bacharelado")], [pos("doutorado", "Direito")])), "nao_serve")

    def test_afins_mesma_grande_area_depende(self):
        # conferência de dezembro/2026: área vizinha da mesma grande área fica a juízo da banca
        v = vaga(("qualquer", [exig(["doutorado"], "Economia", afins=True)]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Direito")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Zootecnia")])), "nao_serve")
        v = vaga(("qualquer", [exig(["doutorado"], "Economia")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Direito")])), "nao_serve")

    def test_tese_na_area(self):
        com_enfase = vaga(("qualquer", [dict(exig(["doutorado"], "Química", tese=True), nota="tese em síntese orgânica")]))
        self.assertEqual(nivel(com_enfase, perfil(self.P, [pos("doutorado", "Química")])), "depende_da_banca")
        sem_enfase = vaga(("qualquer", [exig(["doutorado"], "Química", tese=True)]))
        self.assertEqual(nivel(sem_enfase, perfil(self.P, [pos("doutorado", "Química")])), "pode_servir")

    def test_residencia_conta_como_especializacao(self):
        v = vaga(([grad("Medicina")], [exig(["especializacao"], area("Ciências da Saúde", "grande_area_capes"))]))
        p = perfil([("Medicina", None)], [pos("residencia", "Pediatria", area_capes="Medicina II")])
        self.assertEqual(nivel(v, p), "pode_servir")

    def test_titulo_em_curso_depende(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Química")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Química", concluida=False)])), "depende_da_banca")

    def test_qualquer_area(self):
        v = vaga(("qualquer", [exig(["doutorado"])]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Direito")])), "pode_servir")

    def test_ciencias_na_pos_e_titulo_generico(self):
        self.assertEqual(cat.nome_canonico("Ciências", "pos"), "Ciências (título de pós-graduação sem área)")
        self.assertEqual(cat.nome_canonico("Licenciatura em Ciências", "graduacao"), "Ciências")


class Rodada4(unittest.TestCase):
    P = [("Medicina", None)]

    def test_medicina_pela_area_declarada(self):
        v = vaga(([grad("Medicina")], [exig(["doutorado"], "Medicina", afins=True)]))
        p = perfil(self.P, [pos("doutorado", "Tocoginecologia", area_capes="Medicina II")])
        self.assertEqual(nivel(v, p), "pode_servir")

    def test_nome_amplo_na_mesma_area_declarada_depende(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Ciências Sociais")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Sociologia", area_capes="Sociologia")])), "depende_da_banca")
        v = vaga(("qualquer", [exig(["especializacao"], "Letras")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("mestrado", "Linguística", area_capes="Linguística e Literatura")])), "nao_serve")

    def test_nome_generico_com_area_declarada_fora(self):
        v = vaga(("qualquer", [exig(["doutorado"], area("Engenharia", "grande_area_capes"))]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Engenharia Agrícola", area_capes="Ciências Agrárias I")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Engenharia Agrícola", area_capes="Engenharias I")])), "pode_servir")

    def test_tese_na_area_do_concurso(self):
        e = exig(["doutorado"], "Engenharia Agrícola", tese=True)
        base = {"requisito_interpretado": {"caminhos": [{"graduacao": [], "graduacao_qualquer": True, "graduacao_afins": False,
                                                        "exigencias": [e], "outras_exigencias": []}], "ambiguo": False, "nota": None}}
        q = pos("doutorado", "Engenharia Agrícola", area_capes="Ciências Agrárias I")
        r = lambda area_vaga: C.NOME_NIVEL[C.avaliar_vaga(cat, dict(base, area_conhecimento=area_vaga), perfil(self.P, [q]))[0].nivel]
        self.assertEqual(r("Engenharia de Água e Solo"), "depende_da_banca")
        self.assertEqual(r("Engenharia Agrícola"), "pode_servir")


class Rodada5(unittest.TestCase):
    P = [("Letras", "licenciatura")]

    def test_recorte_pelo_nome_pode_servir(self):
        v = vaga(("qualquer", [exig(["mestrado"], "Psicologia", area("Psicologia", "area_capes"))]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("mestrado", "Psicologia Social")])), "pode_servir")

    def test_literatura_nao_e_linguistica(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Linguística", "Linguística Aplicada")]))
        p = perfil(self.P, [pos("doutorado", "Estudos Literários", area_capes="Linguística e Literatura")])
        self.assertEqual(nivel(v, p), "nao_serve")
        v = vaga(("qualquer", [exig(["doutorado"], "Letras")]))
        self.assertEqual(nivel(v, p), "depende_da_banca")

    def test_concentracao_declarada_diferente_nao_serve(self):
        v = vaga(("qualquer", [exig(["doutorado"], "Química Analítica")]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Química", concentracao="Química Orgânica")])), "nao_serve")
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Química")])), "depende_da_banca")

    def test_area_declarada_com_concentracoes_listadas(self):
        v = vaga(("qualquer", [exig(["doutorado"], area("Medicina Veterinária", "area_capes", "Clínica Veterinária"))]))
        p = perfil(self.P, [pos("doutorado", "Ciências Veterinárias", area_capes="Medicina Veterinária")])
        self.assertEqual(nivel(v, p), "depende_da_banca")

    def test_area_do_concurso_que_contem_o_programa(self):
        a = dict(area("Teoria e História da Arqueologia"), area_do_concurso=True)
        v = vaga(("qualquer", [exig(["doutorado"], a)]))
        self.assertEqual(nivel(v, perfil(self.P, [pos("doutorado", "Arqueologia", area_capes="Antropologia / Arqueologia")])), "pode_servir")


class Rodada6(unittest.TestCase):
    def test_certificacao_que_o_perfil_nao_registra_depende(self):
        v = vaga(([grad("Enfermagem")], [exig(["mestrado"], "Enfermagem"), exig(["certificacao"], "Saúde do Adulto e do Idoso")]))
        p = perfil([("Enfermagem", "bacharelado")], [pos("doutorado", "Enfermagem", area_capes="Enfermagem")])
        self.assertEqual(nivel(v, p), "depende_da_banca")
        sem_mestrado = perfil([("Enfermagem", "bacharelado")], [])
        self.assertEqual(nivel(v, sem_mestrado), "nao_serve")


class Decisoes16Dez(unittest.TestCase):
    """Decisões do Samuel de 16/12/2026, etapa 1 da liberação do alerta de concurso novo."""

    def afins(self, pedida, curso, programa, n="doutorado", niveis=("doutorado",), **k):
        v = vaga(("qualquer", [exig(list(niveis), pedida, afins=k.pop("afins", True))]))
        return nivel(v, perfil([(curso, None)], [pos(n, programa, **k)]))

    def test_grande_area_vizinha_depende(self):
        self.assertEqual(self.afins("Ciência Política", "Direito", "Direito"), "depende_da_banca")  # UFG 22, vaga 11
        self.assertEqual(self.afins("Farmacologia", "Enfermagem", "Enfermagem"), "depende_da_banca")
        self.assertEqual(self.afins("Engenharia de Bioprocessos", "Farmácia", "Ciências Farmacêuticas"), "depende_da_banca")
        self.assertEqual(self.afins("Ciência Política", "Direito", "Direito", afins=False), "nao_serve")

    def test_grande_area_distante_nao_serve(self):
        self.assertEqual(self.afins("Zoologia", "Letras", "Linguística"), "nao_serve")
        self.assertEqual(self.afins("Letras", "Engenharia Mecânica", "Engenharia Mecânica"), "nao_serve")
        self.assertEqual(self.afins("Educação", "Física", "Física"), "nao_serve")  # custo conhecido: Exatas e Humanas ficou fora

    def test_multidisciplinar_e_vizinha_de_todas(self):
        self.assertEqual(self.afins("Física", "Pedagogia", "Ensino de Ciências e Matemática"), "depende_da_banca")

    def test_graduacao_na_grande_area_pedida_depende(self):
        self.assertEqual(self.afins("Física", "Física", "Educação"), "depende_da_banca")
        self.assertEqual(self.afins("Física", "Pedagogia", "Educação"), "nao_serve")

    def test_afinidade_nao_dispensa_o_nivel_nem_alcanca_a_residencia(self):
        self.assertEqual(self.afins("Ciência Política", "Direito", "Direito", n="mestrado"), "nao_serve")
        self.assertEqual(self.afins("Farmacologia", "Medicina", "Cardiologia", n="residencia"), "nao_serve")
        self.assertEqual(self.afins("Cardiologia", "Ciências Biológicas", "Genética", niveis=("residencia",)), "nao_serve")

    def test_area_declarada_decide_a_vizinhanca(self):
        self.assertEqual(self.afins("Zoologia", "Letras", "Estudos de Linguagens", area_capes="Linguística e Literatura"), "nao_serve")

    def test_pares_usam_as_grandes_areas_do_catalogo(self):
        do_catalogo = {C.chave(a["grande_area"]) for a in cat.areas.values()}
        self.assertEqual(len(C.VIZINHAS), 13)
        self.assertTrue({x for par in C.VIZINHAS for x in par} <= do_catalogo)
        self.assertIn(C.MULTIDISCIPLINAR, do_catalogo)

    def test_nome_de_grande_area_como_curso(self):
        eng = vaga(([grad("Engenharia")], []))
        self.assertEqual(nivel(eng, perfil([("Engenharia Civil", "bacharelado")])), "pode_servir")
        self.assertEqual(nivel(eng, perfil([("Mecatrônica", "bacharelado")])), "depende_da_banca")
        self.assertEqual(nivel(eng, perfil([("Mecatrônica", "tecnologo")])), "nao_serve")
        self.assertEqual(nivel(eng, perfil([("Direito", "bacharelado")])), "nao_serve")
        hum = vaga(([grad("Ciências Humanas", "licenciatura")], []))  # IFSP 183, vaga 11
        self.assertEqual(nivel(hum, perfil([("História", "licenciatura")])), "depende_da_banca")
        self.assertEqual(nivel(hum, perfil([("História", "bacharelado")])), "nao_serve")
        hab = vaga(([grad("Ciências Humanas", "licenciatura", habilitacao="História")], []))  # UFMA 400, vaga 30
        self.assertEqual(nivel(hab, perfil([("Filosofia", "licenciatura")])), "nao_serve")

    def test_motivo_so_fala_em_tese_quando_o_edital_fala(self):
        def motivos(nota):
            e = exig(["doutorado"], area("Psicologia"), tese=True)
            e["nota"] = nota
            r, _ = C.avaliar_vaga(cat, vaga(("qualquer", [e])), perfil([("Psicologia", None)], [pos("doutorado", "Psicologia")]))
            self.assertEqual(C.NOME_NIVEL[r.nivel], "depende_da_banca")
            return " ".join(r.motivos)
        self.assertNotIn("tese", motivos("a afinidade com a área da vaga é julgada pela banca"))
        self.assertIn("depende da banca: a afinidade", motivos("a afinidade com a área da vaga é julgada pela banca"))
        self.assertIn("tese ou dissertação", motivos("tese na área de Psicologia Hospitalar"))


    def test_titulo_na_area_da_saude(self):  # UFMA 400, vaga 23
        saude = exig(["doutorado"], area("Ciências da Saúde", "grande_area_capes"))
        viz = exig(["doutorado"], area("Ciências Biológicas I", "area_capes"), area("Psicologia", "area_capes"), tese=True)
        viz["nota"] = "o edital pede título na área da Saúde e não remete à tabela da CAPES; se o programa, de área vizinha, conta como da Saúde fica a juízo da banca"
        v = vaga(("qualquer", [saude]), ("qualquer", [viz]))
        bio = [("Biomedicina", None)]
        self.assertEqual(nivel(v, perfil(bio, [pos("doutorado", "Enfermagem")])), "pode_servir")
        self.assertEqual(nivel(v, perfil(bio, [pos("doutorado", "Genética", area_capes="Ciências Biológicas I")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil(bio, [pos("doutorado", "História")])), "nao_serve")
        r, _ = C.avaliar_vaga(cat, v, perfil(bio, [pos("doutorado", "Genética")]))
        self.assertEqual(C.NOME_NIVEL[r.nivel], "depende_da_banca")
        self.assertNotIn("o edital pede a área", " ".join(r.motivos))
        self.assertIn("não remete à tabela da CAPES", " ".join(r.motivos))


class Conferencia16Dez(unittest.TestCase):
    """Correções da conferência independente de 16/12/2026 (vagas compatíveis que ficavam escondidas)."""

    def test_graduacao_afim_de_grande_area_vizinha(self):  # UFG 22, vaga 32
        v = vaga(([grad("Ciências Biológicas")], [exig(["doutorado"], area("Ciências Biológicas"), afins=True)]))
        v["requisito_interpretado"]["caminhos"][0]["graduacao_afins"] = True
        self.assertEqual(nivel(v, perfil([("Enfermagem", "bacharelado")], [pos("doutorado", "Fisiologia")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Direito", "bacharelado")], [pos("doutorado", "Fisiologia")])), "nao_serve")
        so_grad = vaga(([grad("Fisioterapia")], []))
        so_grad["requisito_interpretado"]["caminhos"][0]["graduacao_afins"] = True
        self.assertEqual(nivel(so_grad, perfil([("Filosofia", "bacharelado")])), "nao_serve")  # sem pós exigida, a vizinhança não basta
        # graduação só vizinha e pós só vizinha: dois elos fracos, continua fora
        self.assertEqual(nivel(v, perfil([("Enfermagem", "bacharelado")], [pos("doutorado", "Enfermagem")])), "nao_serve")

    def test_nome_amplo_sem_area_declarada(self):  # UFRRJ 56, vaga 16: "Doutorado em Letras"
        v = vaga(([grad("Letras")], [exig(["doutorado"], area("Letras"))]))
        self.assertEqual(nivel(v, perfil([("Letras", "licenciatura")], [pos("doutorado", "Linguística")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Letras", "licenciatura")], [pos("doutorado", "História")])), "nao_serve")

    def test_ciencias_medicas_e_educacao_cobrem_areas_vizinhas(self):  # UFC 48, vaga 50; UFG 22, vaga 01
        med = vaga(([grad("Medicina")], [exig(["doutorado"], area("Ciências Médicas"))]))
        self.assertEqual(nivel(med, perfil([("Medicina", None)], [pos("doutorado", "Tocoginecologia", area_capes="Medicina II")])), "depende_da_banca")
        edu = vaga(([grad("Pedagogia")], [exig(["doutorado"], area("Educação"))]))
        self.assertEqual(nivel(edu, perfil([("Pedagogia", None)], [pos("doutorado", "Ensino de Ciências e Matemática", area_capes="Ensino")])), "depende_da_banca")
        self.assertEqual(nivel(edu, perfil([("Pedagogia", None)], [pos("doutorado", "Química", area_capes="Química")])), "nao_serve")

    def test_curso_sem_a_palavra_engenharia(self):  # UNIFEI 59, vaga 02
        v = vaga(([grad("Engenharia de Controle e Automação")], []))
        self.assertEqual(nivel(v, perfil([("Controle e Automação", "bacharelado")])), "depende_da_banca")
        self.assertEqual(nivel(vaga(([grad("Engenharia Química")], [])), perfil([("Química", "bacharelado")])), "nao_serve")

    def test_grande_area_com_programa_de_area_incerta(self):  # UFRB 01
        v = vaga(([grad("Agronomia")], [exig(["doutorado"], area("Ciências Agrárias", "grande_area_capes"))]))
        self.assertEqual(nivel(v, perfil([("Agronomia", "bacharelado")], [pos("doutorado", "Agronegócio")])), "depende_da_banca")
        self.assertEqual(nivel(v, perfil([("Agronomia", "bacharelado")], [pos("doutorado", "Direito")])), "nao_serve")


class NomesDaConfirmacao(unittest.TestCase):
    """A regra "graduação fora da lista, mas da mesma área" foi testada em 16/12/2026 e reprovada na confirmação
    (15 de 20 decisões erradas). Ficou só o par de nomes que a confirmação mostrou."""

    def test_graduacao_da_mesma_area_fora_da_lista_continua_fora(self):
        v = vaga(([grad("Ciência da Computação")], [exig(["mestrado"], area("Engenharia Elétrica"))]))
        self.assertEqual(nivel(v, perfil([("Engenharia Elétrica", "bacharelado")], [pos("mestrado", "Engenharia Elétrica")])), "nao_serve")

    def test_nomes_proximos_novos(self):  # UFMT 2, vagas 36 e 59
        self.assertEqual(nivel(vaga(([grad("Análise de Sistemas")], [])), perfil([("Análise e Desenvolvimento de Sistemas", "tecnologo")])), "depende_da_banca")


class CondicaoSemTese(unittest.TestCase):  # UFABC 53, vaga 52
    def test_qualquer_doutor_com_condicao_que_nao_e_tese(self):
        e = exig(["doutorado"], tese=True)
        e["nota"] = "além do título de doutor, o edital exige formação comprovada em Libras"
        v = vaga(("qualquer", [e]))
        v["area_conhecimento"] = "Libras"
        r, _ = C.avaliar_vaga(cat, v, perfil([("Física", None)], [pos("doutorado", "Física")]))
        self.assertEqual(C.NOME_NIVEL[r.nivel], "depende_da_banca")
        self.assertIn("depende da banca: além do título de doutor", " ".join(r.motivos))
        e["nota"] = "tese em Libras"
        self.assertEqual(nivel(v, perfil([("Física", None)], [pos("doutorado", "Física")])), "nao_serve")


class Vaga(unittest.TestCase):
    def test_ambiguo_rebaixa(self):
        v = vaga(([grad("Química")], []), ambiguo=True, nota="duas leituras")
        self.assertEqual(nivel(v, perfil([("Química", None)])), "depende_da_banca")

    def test_melhor_caminho_vale(self):
        v = vaga(([grad("Física")], []), ([grad("Química")], []))
        self.assertEqual(nivel(v, perfil([("Química", None)])), "pode_servir")


if __name__ == "__main__":
    unittest.main()
