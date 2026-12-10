"""Testes da fila do envio diário (área do aluno). Rodar: python3 -m unittest alertas/test_fila_envio.py"""
import datetime as dt, json, os, subprocess, sys, tempfile, unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import cifra  # noqa: E402
import fila_envio as F  # noqa: E402

# Vetor fixo, o mesmo de testes/test_envio.py na área do aluno: as duas pontas têm de concordar.
VETOR_PRIV = "AQIDBAUGBwgJCgsMDQ4PEBESExQVFhcYGRobHB0eHyA"
VETOR_PUB = "B6N8vBQgk8i3VdwbEOhstCY3StFqqFPtC9_AsrhtHHw"
VETOR = {"v": 1, "alg": "X25519-HKDF-SHA256-ChaCha20Poly1305", "para": VETOR_PUB,
         "epk": "WGmv9FBUlzLLqu1eXfmzCm2jHLDldCutWtShp2jxpns",
         "ct": "v76PPCWgAJmyR6vsXWpMNaJyd7ZWL6DHMonC0jLVfw5XTEU-U0Bpptl-bw8okDYOA9LmBclL1kc"}

H = dt.date(2026, 12, 11)


def fixa(d, h=None):
    return {"forma": "fixa", "data": d, "hora": h}


def jan(i, f):
    return {"forma": "janela", "inicio": {"data": i, "hora": None}, "fim": {"data": f, "hora": None}}


def vigia(pasta, concursos):
    """concursos: {slug: (vagas, eventos)} num vigia falso."""
    for slug, (vagas, eventos) in concursos.items():
        os.makedirs(os.path.join(pasta, "extracoes", slug), exist_ok=True)
        evs = [dict({"estado": "vigente", "escopo": "geral", "id": f"ev-{k:04d}",
                     "fonte": {"documento": f"documentos/{slug}/edital.pdf", "item": "9.1"}}, **e)
               for k, e in enumerate(eventos, 1)]
        with open(os.path.join(pasta, "extracoes", slug, f"concurso-{slug}.json"), "w") as fh:
            json.dump({"sigla": "IFTESTE", "numero_edital": "77/2026", "url_oficial": "https://exemplo.edu.br/c",
                       "data_publicacao": {"valor": "2026-12-10"}, "vagas": vagas, "eventos": evs}, fh)
    return pasta


VAGAS = [{"codigo": {"numero": "16", "literal": "Letras"}, "area_conhecimento": "Letras",
          "requisito_literal": "Licenciatura em Letras", "requisito_interpretado": {"caminhos": []}},
         {"codigo": {"numero": "17", "literal": "Química"}, "area_conhecimento": "Química"}]
EVENTOS = [
    {"tipo_evento": "prova", "etapa_ref": "objetiva", "descricao_literal": "Prova objetiva", "data": fixa("2026-12-13", "08:00")},
    {"tipo_evento": "procedimento_cotas", "descricao_literal": "Procedimento de heteroidentificação", "data": fixa("2026-12-13")},
    {"tipo_evento": "procedimento_cotas", "descricao_literal": "Avaliação biopsicossocial da deficiência", "data": fixa("2026-12-13", "14:00")},
    {"tipo_evento": "procedimento_cotas", "descricao_literal": "Verificação documental dos candidatos", "data": fixa("2026-12-13", "16:00")},
    {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["16"],
     "descricao_literal": "Realização da Prova de Desempenho Didático (PDD)", "data": fixa("2026-12-18", "09:00")},
]


class Cifra(unittest.TestCase):
    def test_vetor_igual_ao_da_area(self):
        self.assertEqual(cifra.chave_publica(VETOR_PRIV), VETOR_PUB)
        self.assertEqual(cifra.decifrar(VETOR, VETOR_PRIV), b'{"dia":"2026-12-11"}')

    def test_ida_e_volta_e_outra_chave(self):
        env = cifra.cifrar(b"abc" * 1000, VETOR_PUB)
        self.assertEqual(cifra.decifrar(env, VETOR_PRIV), b"abc" * 1000)
        self.assertNotIn("abc", json.dumps(env))
        with self.assertRaises(ValueError):
            cifra.decifrar(env, cifra._b64e(bytes(range(40, 72))))


class Texto(unittest.TestCase):
    def test_sem_cabecalho_fonte_sair_e_sigla(self):
        msg = ("Radar Aula Nota 10 · IFTESTE 77/2026\n\nDatas que se aproximam:\n• 18/12: Prova de Desempenho Didático (PDD) "
               "(faltam 7 dias)\n\nFonte: Edital, item 9.1.\nA informação oficial é sempre a do edital. Confira em x.\n\n"
               "Para não receber mais, responda SAIR.")
        t = F.texto_do_aluno(msg)
        self.assertTrue(t.startswith("Datas que se aproximam:\n• 18/12: Prova de Desempenho Didático (faltam 7 dias)"))
        self.assertNotIn("Fonte:", t)
        self.assertNotIn("SAIR", t)
        self.assertNotIn("PDD", t)
        self.assertNotIn("Radar Aula Nota 10", t)


class Fila(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.v = vigia(self.tmp.name, {"ifteste-77-2026": (VAGAS, EVENTOS)})

    def tearDown(self):
        self.tmp.cleanup()

    def test_destinos_por_area_e_publico(self):
        f, estado = F.montar(self.v, H, None)
        self.assertTrue(f["base"])
        e = f["editais"]["ifteste-77-2026"]
        self.assertEqual(e["nome"], "IFTESTE 77/2026")
        self.assertIn("16", e["destinos"])
        self.assertIn("geral", e["destinos"])
        g = e["destinos"]["geral"]
        self.assertIn("heteroidentificação", g["com_cota"])
        self.assertNotIn("heteroidentificação", g["sem_cota"])
        self.assertIn("Prova objetiva", e["destinos"]["16"]["sem_cota"])  # a área leva também os gerais
        p = g["por_cota"]
        self.assertIn("heteroidentificação", p["negros"])
        self.assertNotIn("biopsicossocial", p["negros"])
        self.assertIn("biopsicossocial", p["pcd"])
        self.assertNotIn("heteroidentificação", p["pcd"])
        for t in (p["negros"], p["pcd"], p["indigenas"]):  # a que não cita modalidade vai a todo cotista
            self.assertIn("Verificação documental", t)
        self.assertNotIn("Verificação documental", g["sem_cota"])
        self.assertIn("biopsicossocial", p["negros,pcd"])
        self.assertIn("heteroidentificação", p["negros,pcd"])
        self.assertNotIn("PDD", json.dumps(f, ensure_ascii=False))
        self.assertEqual(f["concursos_novos"], [])  # linha de base não tem concurso novo
        self.assertEqual(estado["gerado_em"], H.isoformat())

    def test_sabado_tem_rodada_e_a_vespera_de_sexta_continua(self):
        # Decisão do Samuel de 10/12/2026: o envio aos alunos sai todos os dias. O gatilho que cai no sábado (dois dias
        # antes de um resultado de segunda) sai no sábado, e não mais no domingo. A regra do leitor não mudou: o
        # compromisso de sábado continua avisado na sexta, como véspera.
        with tempfile.TemporaryDirectory() as pasta:
            v = vigia(pasta, {"ifteste-77-2026": (VAGAS, [
                {"tipo_evento": "resultado", "descricao_literal": "Resultado da prova objetiva", "data": fixa("2026-12-21")},
                {"tipo_evento": "procedimento_cotas", "data": fixa("2026-12-19", "08:30"),
                 "descricao_literal": "Avaliação presencial para caracterização da deficiência; o não comparecimento exclui"}])})
            _, quinta = F.montar(v, dt.date(2026, 12, 17), None)
            f, sexta = F.montar(v, dt.date(2026, 12, 18), quinta)
            g = f["editais"]["ifteste-77-2026"]["destinos"]["geral"]
            self.assertIn("Avaliação presencial", g["com_cota"])  # véspera do compromisso de sábado
            self.assertNotIn("Resultado da prova objetiva", g["com_cota"])
            f, _ = F.montar(v, dt.date(2026, 12, 19), sexta)
            self.assertIn("Resultado da prova objetiva", f["editais"]["ifteste-77-2026"]["destinos"]["geral"]["sem_cota"])

    def test_concurso_novo_com_vagas_e_prazo(self):
        _, estado = F.montar(self.v, H, None)
        vigia(self.v, {"ifnovo-5-2026": (VAGAS, [{"tipo_evento": "inscricao", "descricao_literal": "Inscrições",
                                                  "data": {"forma": "janela", "inicio": {"data": "2026-12-14", "hora": None},
                                                           "fim": {"data": "2027-01-15", "hora": "18:00"}}}])})
        arq = os.path.join(self.v, "extracoes", "ifnovo-5-2026", "concurso-ifnovo-5-2026.json")
        c = json.load(open(arq))
        c["inscricao"] = {"padrao": {"inscricao_inicio": {"valor": "2026-12-14"}, "inscricao_fim": {"valor": "2027-01-15"}}}
        json.dump(c, open(arq, "w"))
        f, _ = F.montar(self.v, H + dt.timedelta(days=1), estado)
        self.assertEqual([c["id"] for c in f["concursos_novos"]], ["ifnovo-5-2026"])
        v = f["concursos_novos"][0]["vagas"][0]
        self.assertEqual((v["codigo"], v["inscricao_fim"], v["hora_fim"], v["inscricao_inicio"]),
                         ("16", "2027-01-15", "18:00", "2026-12-14"))
        self.assertEqual(v["requisito_literal"], "Licenciatura em Letras")

    def test_uma_rodada_por_dia_e_fila_cifrada(self):
        with tempfile.TemporaryDirectory() as s:
            chave = os.path.join(s, "chave.txt")
            open(chave, "w").write(VETOR_PUB + "\n")
            estado = os.path.join(s, "estado.json")
            cmd = [sys.executable, os.path.join(AQUI, "fila_envio.py"), "--vigia", self.v, "--estado", estado,
                   "--chave", chave, "--saida", s, "--hoje", H.isoformat()]
            r = subprocess.run(cmd, capture_output=True, text=True, check=True)
            self.assertIn("base=True", r.stdout)
            env = json.load(open(os.path.join(s, "fila.cifrada.json")))
            f = json.loads(cifra.decifrar(env, VETOR_PRIV))
            self.assertEqual(f["dia"], H.isoformat())
            self.assertNotIn("Prova", open(os.path.join(s, "fila.cifrada.json")).read())
            self.assertEqual(json.load(open(os.path.join(s, "ultima.json")))["editais"], 1)
            r = subprocess.run(cmd, capture_output=True, text=True, check=True)
            self.assertIn("já foi gerada", r.stdout)


if __name__ == "__main__":
    unittest.main()
