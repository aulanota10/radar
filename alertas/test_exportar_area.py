"""Testes do exportador da agenda para a área do aluno. Rodar: python3 -m unittest alertas/test_exportar_area.py"""
import datetime as dt, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import exportar_area as X

H = dt.date(2026, 12, 10)


def fixa(d, h=None):
    return {"forma": "fixa", "data": d, "hora": h}


def jan(i, f):
    return {"forma": "janela", "inicio": {"data": i, "hora": None}, "fim": {"data": f, "hora": None}}


def vaga(cod, nome, req=None):
    return {"codigo": {"numero": cod, "literal": nome}, "area_conhecimento": nome,
            **({"requisito_literal": req} if req else {})}


def montar(concursos, dados, pacotes=None):
    """concursos: {slug: (vagas, eventos)}; devolve a exportação sobre um vigia falso."""
    with tempfile.TemporaryDirectory() as v:
        for slug, (vagas, eventos, *extra) in concursos.items():
            os.makedirs(os.path.join(v, "extracoes", slug))
            evs = [dict({"estado": "vigente", "escopo": "geral", "id": f"ev-{k:04d}"}, **e) for k, e in enumerate(eventos, 1)]
            with open(os.path.join(v, "extracoes", slug, f"concurso-{slug}.json"), "w") as fh:
                json.dump({"sigla": "TESTE", "numero_edital": "1/2026", "url_oficial": "https://exemplo.edu.br/c",
                           "vagas": vagas, "eventos": evs, **(extra[0] if extra else {})}, fh)
        if pacotes:
            with open(os.path.join(v, "extracoes", "pacotes.json"), "w") as fh:
                json.dump(pacotes, fh)
        return X.montar(v, {"atualizado": "10/12/2026", "concursos": dados}, None, H)


EVENTOS = [
    {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "(período para) Realização da Prova de Desempenho Didático (PDD)",
     "data": jan("2027-04-19", "2027-04-29")},
    {"tipo_evento": "recurso", "descricao_literal": "Recurso contra o resultado preliminar", "data": fixa("2027-02-16", "18:00")},
    {"tipo_evento": "procedimento_cotas", "descricao_literal": "Procedimento de heteroidentificação", "data": fixa("2027-05-17")},
    {"tipo_evento": "outro", "descricao_literal": "Avaliação recursal dos procedimentos", "data": fixa("2027-05-20")},
    {"tipo_evento": "inscricao", "descricao_literal": "Período de inscrição", "data": jan("2026-10-13", "2026-11-13")},
    {"tipo_evento": "resultado", "etapa_ref": "didatica", "descricao_literal": "Resultado da prova didática da área 02",
     "escopo": ["02"], "data": fixa("2027-05-04")},
    {"tipo_evento": "resultado", "descricao_literal": "Resultado da prova objetiva", "data": fixa("2027-02-12")},
    {"tipo_evento": "resultado", "descricao_literal": "Resultado da prova objetiva", "data": fixa("2027-02-12")},
]
DADOS = [{"id": "t", "sigla": "TESTE", "link_oficial": "https://radar.exemplo/t", "inscricao": {"situacao": "encerrada"}}]


class Exportacao(unittest.TestCase):
    def setUp(self):
        self.d = montar({"t": ([vaga("01", "Letras"), vaga("02", "Química")], EVENTOS)}, DADOS)
        self.c = self.d["concursos"][0]
        self.por_rotulo = {e["rotulo"]: e for e in self.c["eventos"]}

    def test_concurso_tem_nome_link_e_areas(self):
        self.assertEqual(self.c["nome"], "TESTE 1/2026")
        self.assertEqual(self.c["link"], "https://exemplo.edu.br/c")
        self.assertEqual([a["id"] for a in self.c["areas"]], ["01", "02"])

    def test_periodo_da_prova_sai_como_periodo(self):
        e = next(e for e in self.c["eventos"] if e["tipo"] == "prova")
        self.assertTrue(e["quando"].startswith("período provável de 19/04/2027"))
        self.assertIn("só o período", e["nota"])
        self.assertNotIn("(período para)", e["rotulo"])

    def test_sigla_da_prova_didatica_nao_aparece(self):
        self.assertNotIn("PDD", json.dumps(self.d, ensure_ascii=False))
        self.assertEqual(X.sem_sigla("Convocação para a PDD"), "Convocação para a prova de desempenho didático")

    def test_prazo_e_limite(self):
        self.assertEqual(self.por_rotulo["Recurso contra o resultado preliminar"]["quando"], "até 16/02/2027 (terça), 18:00")

    def test_evento_de_cota_vem_marcado(self):
        self.assertEqual(self.por_rotulo["Procedimento de heteroidentificação"]["publico"], "cota")
        self.assertEqual(self.por_rotulo["Recurso contra o resultado preliminar"]["publico"], "todos")

    def test_etapa_interna_da_comissao_nao_sai(self):
        self.assertFalse(any("recursal" in e["rotulo"] for e in self.c["eventos"]))

    def test_data_passada_nao_sai(self):
        self.assertNotIn("Período de inscrição", self.por_rotulo)

    def test_evento_de_area_leva_so_a_area(self):
        self.assertEqual(self.por_rotulo["Resultado da prova didática da área 02"]["areas"], ["02"])
        self.assertIsNone(self.por_rotulo["Recurso contra o resultado preliminar"]["areas"])

    def test_linha_repetida_sai_uma_vez(self):
        self.assertEqual(sum(1 for e in self.c["eventos"] if e["rotulo"] == "Resultado da prova objetiva"), 1)

    def test_avisos_previstos_pela_regra_do_leitor(self):  # seção 17: a área mostra quando o aluno será avisado
        p = lambda trecho: next(e for r, e in self.por_rotulo.items() if trecho in r)  # noqa: E731
        self.assertEqual(p("Desempenho Didático")["avisos"], [["ini", [30, 15, 7]]])  # período provável: REGRA_PERIODO
        self.assertEqual(p("Recurso contra")["avisos"], [["fim", [1, 0]]])  # prazo fixo conta do último dia
        self.assertEqual(p("heteroidentificação")["avisos"], [["ini", [2, 0]]])
        self.assertEqual(p("Resultado da prova objetiva")["avisos"], [["ini", [2]]])
        for e in self.c["eventos"]:  # é a própria regra do leitor, sem cópia
            self.assertEqual(e.get("avisos"), X.avisos_previstos(*self._origem(e)))

    def _origem(self, x):
        evs = [dict({"estado": "vigente", "escopo": "geral", "id": f"ev-{k:04d}"}, **e) for k, e in enumerate(EVENTOS, 1)]
        e = next(e for e in evs if e["id"] == x["id"])
        return e, evs, X.agenda.tem_resultado_final(evs)

    def test_sem_dado_pessoal_nem_fonte(self):
        chaves = {k for e in self.c["eventos"] for k in e}
        self.assertLessEqual(chaves, {"id", "tipo", "etapa", "areas", "publico", "cotas", "ini", "fim", "hora", "quando", "rotulo", "nota", "link", "avisos"})


class SemExtracaoEPacote(unittest.TestCase):
    def test_concurso_do_radar_sem_extracao_entra_sem_datas(self):
        d = montar({"t": ([], EVENTOS)}, DADOS + [{"id": "ufx-12-2026", "sigla": "UFX", "link_oficial": "https://ufx.br"}])
        c = d["concursos"][1]
        self.assertEqual((c["nome"], c["link"], c["eventos"], c["sem_extracao"]), ("UFX 12/2026", "https://ufx.br", [], True))

    def test_concurso_fora_do_radar_nao_entra(self):
        d = montar({"t": ([], EVENTOS), "outro-1-2026": ([], EVENTOS)}, DADOS)
        self.assertEqual([c["id"] for c in d["concursos"]], ["t"])

    def test_conjunto_do_radar_vira_um_concurso_por_edital(self):  # decisão do Samuel, 10/12/2026
        d = montar({"m-1-2026": ([vaga("01", "Física")], EVENTOS[1:2]), "m-2-2026": ([], EVENTOS[2:3])},
                   [{"id": "pac-2026", "sigla": "PAC", "instituicao": "Universidade PAC", "uf": "RJ",
                     "link_oficial": "https://pac.br"}], {"pac-2026": ["m-1-2026", "m-2-2026"]})
        self.assertEqual([c["id"] for c in d["concursos"]], ["m-1-2026", "m-2-2026"])
        a, b = d["concursos"]
        self.assertEqual((a["nome"], a["grupo"], a["instituicao"], a["uf"]), ("TESTE 1/2026", "pac-2026", "Universidade PAC", "RJ"))
        self.assertEqual([x["id"] for x in a["areas"]], ["01"])
        self.assertEqual(([e["rotulo"] for e in a["eventos"]], [e["rotulo"] for e in b["eventos"]]),
                         (["Recurso contra o resultado preliminar"], ["Procedimento de heteroidentificação"]))
        self.assertNotIn("pacote", a)


class Gravacao(unittest.TestCase):
    def test_so_regrava_quando_muda(self):
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "a", "agenda-area.json")
            self.assertTrue(X.gravar({"x": 1}, f, dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)))
            self.assertFalse(X.gravar({"x": 1}, f))
            self.assertEqual(json.load(open(f))["gerado_em"], "2026-12-10T12:00:00Z")
            self.assertTrue(X.gravar({"x": 2}, f))


if __name__ == "__main__":
    unittest.main()


class Requisito(unittest.TestCase):
    def test_requisito_de_cada_area(self):  # seção 16: lembrar o aluno de conferir a habilitação
        d = montar({"ifx-1-2026": ([vaga("16", "Letras", "Licenciatura em  Letras (PDD)"), vaga("05", "Química")], EVENTOS)},
                   [{"id": "ifx-1-2026", "sigla": "IFX"}])
        areas = {a["id"]: a for a in d["concursos"][0]["areas"]}
        self.assertEqual(areas["16"]["requisito"], "Licenciatura em Letras")
        self.assertNotIn("requisito", areas["05"])


def ri(curso):
    return {"caminhos": [{"graduacao": [{"nome": curso, "grau": None, "habilitacao": None, "escala": "curso"}],
                          "graduacao_qualquer": False, "graduacao_afins": False, "exigencias": [],
                          "outras_exigencias": ["prova de desempenho didático (PDD) eliminatória"]}],
            "ambiguo": False, "nota": None}


class Busca(unittest.TestCase):  # "Buscar concursos para mim", decisão do Samuel de 16/12/2026
    def areas(self, fim, situacao):
        vagas = [dict(vaga("01", "Letras"), requisito_interpretado=ri("Letras")), vaga("02", "Química")]
        insc = {"inscricao": {"padrao": {"inscricao_inicio": {"valor": "2026-11-01"}, "inscricao_fim": {"valor": fim}}}} if fim else {}
        d = montar({"ifx-1-2026": (vagas, [], insc)}, [{"id": "ifx-1-2026", "sigla": "IFX", "inscricao": {"situacao": situacao}}])
        return {a["id"]: a for a in d["concursos"][0]["areas"]}

    def test_vaga_com_inscricao_aberta_leva_a_leitura_e_as_datas(self):
        a = self.areas("2026-12-20", "encerrada")
        self.assertEqual((a["01"]["inscricao_inicio"], a["01"]["inscricao_fim"]), ("2026-11-01", "2026-12-20"))
        self.assertEqual(a["01"]["requisito_interpretado"]["caminhos"][0]["graduacao"][0]["nome"], "Letras")
        self.assertEqual(a["01"]["requisito_interpretado"]["caminhos"][0]["outras_exigencias"], ["prova de desempenho didático eliminatória"])
        self.assertNotIn("requisito_interpretado", a["02"])  # vaga sem leitura não entra

    def test_vale_a_data_da_vaga_e_nao_a_situacao_do_radar(self):  # UERJ 2026: o conjunto aberto, o edital encerrado
        a = self.areas("2026-12-09", "aberta")
        self.assertNotIn("requisito_interpretado", a["01"])

    def test_sem_data_vale_a_situacao_do_radar(self):
        self.assertIn("requisito_interpretado", self.areas(None, "abre_em_breve")["01"])
        self.assertNotIn("requisito_interpretado", self.areas(None, "consultar")["01"])
        self.assertNotIn("requisito_interpretado", self.areas(None, "encerrada")["01"])
