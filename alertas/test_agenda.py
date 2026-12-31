"""Testes de regra do leitor dos alertas. Cada teste nasce de um erro achado numa conferência
(11/10 e amostra de 12/10). Rodar: python3 -m unittest alertas/test_agenda.py"""
import datetime as dt, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agenda as A

H = dt.date(2026, 10, 12)


def jan(i, f, hi=None, hf=None):
    return {"forma": "janela", "inicio": {"data": i, "hora": hi}, "fim": {"data": f, "hora": hf}}


class TextoData(unittest.TestCase):
    def test_periodo_provavel_so_em_evento_pontual(self):  # UFSM 221
        self.assertTrue(A.texto_data(jan("2026-11-08", "2027-02-21"), H, "prova").startswith("período provável"))

    def test_inscricao_longa_e_prazo_firme(self):  # UNILAB 14, UNILA 240, UFRN 108
        t = A.texto_data(jan("2026-10-07", "2026-10-21"), H, "inscricao")
        self.assertNotIn("provável", t)
        self.assertEqual(t, "de 07/10/2026 (quarta) a 21/10/2026 (quarta)")

    def test_janela_de_um_dia_mostra_horas(self):  # UFBA 06, entrega de 30 minutos
        self.assertEqual(A.texto_data(jan("2026-10-19", "2026-10-19", "08:30", "09:00"), H, "entrega_documento"),
                         "19/10/2026 (segunda), das 08:30 às 09:00")

    def test_prazo_fixo_diz_ate(self):  # UFRJ 942, FMUSP 168
        self.assertEqual(A.texto_data({"forma": "fixa", "data": "2026-10-31"}, H, "recurso"), "até 31/10/2026 (sábado)")
        self.assertEqual(A.texto_data({"forma": "fixa", "data": "2026-10-23", "hora": "16:00"}, H, "pagamento"),
                         "até 23/10/2026 (sexta), 16:00")

    def test_entrega_com_hora_e_compromisso(self):  # UFBA 06, entrega logo após o sorteio às 12h
        self.assertEqual(A.texto_data({"forma": "fixa", "data": "2026-10-19", "hora": "12:00"}, H, "entrega_documento"),
                         "19/10/2026 (segunda), às 12:00")

    def test_relativa_sem_unidade_nao_some(self):  # UERJ 233 e 250: "7 depois de"
        t = A.texto_data({"forma": "relativa", "quantidade": 7, "unidade": "nao_informada", "sentido": "apos",
                          "evento_ancora": "divulgação da banca"}, H, "impugnacao_banca")
        self.assertEqual(t, "até 7 (unidade não informada no edital) depois de divulgação da banca")

    def test_relativa_de_prazo_e_limite(self):  # UNESP IBRC 091: "em até 3 dias úteis"
        t = A.texto_data({"forma": "relativa", "quantidade": 3, "unidade": "dias_uteis", "sentido": "apos",
                          "evento_ancora": "resultado"}, H, "entrega_documento")
        self.assertTrue(t.startswith("até 3 dias úteis depois de"))


class Rotulo(unittest.TestCase):
    def test_parentese_de_referencia_sai(self):
        self.assertEqual(A.rotulo({"tipo_evento": "prova", "descricao_literal": "Prova escrita (item 7.2)"}), "Prova escrita")

    def test_parentese_de_conteudo_fica(self):  # UFPE 09: "(verificação ...)" sumia por começar com "ver"
        r = A.rotulo({"tipo_evento": "recurso",
                      "descricao_literal": "Recurso (verificação documental complementar para pessoas indígenas)"})
        self.assertIn("verificação documental", r)

    def test_marca_de_previsao_sobrevive_ao_corte(self):  # UFRN 058, regra de 12/10 do extrator
        r = A.rotulo({"tipo_evento": "resultado_final", "descricao_literal": "Divulgação do resultado final " + "x " * 120 + "(previsão)"})
        self.assertTrue(r.endswith("(previsão)"))

    def test_entrega_individual(self):  # UFBA 06
        self.assertTrue(A.horario_individual({"tipo_evento": "entrega_documento",
                                              "descricao_literal": "Entrega, por cada candidato, no horário do sorteio do seu ponto"}))


def rodar(eventos, hoje, anterior_dia):
    """Roda o leitor sobre um vigia falso com um concurso só e devolve os textos dos avisos agendados."""
    with tempfile.TemporaryDirectory() as v:
        os.makedirs(os.path.join(v, "extracoes", "t"))
        evs = [dict({"estado": "vigente", "escopo": "geral", "id": f"ev-{k:04d}"}, **e) for k, e in enumerate(eventos, 1)]
        with open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w") as fh:
            json.dump({"sigla": "TESTE", "eventos": evs}, fh)
        _, _, avisos, _, _, _ = A.executar(v, hoje, {"gerado_em": anterior_dia.isoformat(), "concursos": {}})
    return [x["texto"] for its in avisos.values() for x in its if x["tipo"] == "agendado"]


class Agendados(unittest.TestCase):
    def test_sorteio_da_ordem_tem_aviso_na_vespera(self):  # UESC 050, UFU 118
        t = rodar([{"tipo_evento": "sorteio_ordem", "descricao_literal": "Sorteio da ordem de apresentação",
                    "data": {"forma": "fixa", "data": "2026-10-14", "hora": "08:00"}}], dt.date(2026, 10, 13), dt.date(2026, 10, 12))
        self.assertEqual(len(t), 1)
        self.assertIn("às 08:00", t[0])

    def test_sorteio_de_turma_tem_aviso(self):  # UFTM 28, UFRPE 21
        t = rodar([{"tipo_evento": "sorteio_turma", "descricao_literal": "Sorteio dos candidatos por turmas, presença obrigatória",
                    "data": {"forma": "fixa", "data": "2026-10-20", "hora": "13:15"}}], dt.date(2026, 10, 13), dt.date(2026, 10, 12))
        self.assertEqual(len(t), 1)

    def test_instalacao_de_tipo_outro_avisa_com_antecedencia(self):  # UFMG 1638, UNILA 240
        t = rodar([{"tipo_evento": "outro", "descricao_literal": "Sessão de instalação dos trabalhos, presença obrigatória",
                    "data": {"forma": "fixa", "data": "2026-10-19", "hora": "13:00"}}], dt.date(2026, 10, 12), dt.date(2026, 10, 11))
        self.assertEqual(len(t), 1)  # 7 dias antes; antes só saía 2 dias antes

    def test_tramite_de_tipo_outro_continua_so_dois_dias_antes(self):
        t = rodar([{"tipo_evento": "outro", "descricao_literal": "Envio do processo à Unidade",
                    "data": {"forma": "fixa", "data": "2026-10-19"}}], dt.date(2026, 10, 12), dt.date(2026, 10, 11))
        self.assertEqual(t, [])

    def test_recurso_com_data_fixa_e_ultimo_dia(self):  # UFRJ 942: "ini 0" anunciava o último dia como abertura
        t = rodar([{"tipo_evento": "recurso", "descricao_literal": "Recurso contra a homologação",
                    "data": {"forma": "fixa", "data": "2026-10-31"}}], dt.date(2026, 10, 30), dt.date(2026, 10, 29))
        self.assertEqual(len(t), 1)
        self.assertIn("último dia", t[0])

    def test_ultimo_dia_de_inscricao_isencao_e_pagamento_tem_aviso(self):  # decisão de 17/12/2026
        dia, vespera = dt.date(2026, 10, 23), dt.date(2026, 10, 22)
        for ev in ({"tipo_evento": "inscricao", "descricao_literal": "Inscrições",
                    "data": {"forma": "janela", "inicio": {"data": "2026-10-01"}, "fim": {"data": "2026-10-23", "hora": "23:59"}}},
                   {"tipo_evento": "isencao_pedido", "descricao_literal": "Pedido de isenção",
                    "data": {"forma": "janela", "inicio": {"data": "2026-10-01"}, "fim": {"data": "2026-10-23"}}},
                   {"tipo_evento": "pagamento", "descricao_literal": "Pagamento da taxa",
                    "data": {"forma": "fixa", "data": "2026-10-23", "hora": "22:00"}}):
            t = rodar([ev], dia, vespera)
            self.assertEqual(len(t), 1, (ev["tipo_evento"], t))
            self.assertIn("é hoje", t[0])
            self.assertEqual(rodar([ev], vespera, vespera - dt.timedelta(days=1)), [], ev["tipo_evento"])  # véspera segue sem aviso

    def test_pagamento_com_hora_diz_ate(self):  # FMUSP 168
        t = rodar([{"tipo_evento": "pagamento", "descricao_literal": "Pagamento da taxa",
                    "data": {"forma": "fixa", "data": "2026-10-23", "hora": "16:00"}}], dt.date(2026, 10, 21), dt.date(2026, 10, 20))
        self.assertEqual(len(t), 1)
        self.assertIn("até 16:00", t[0])
        self.assertIn("último dia", t[0])

    def test_aviso_da_prova_leva_o_sorteio_anterior(self):  # simulação de 12/10: UERJ, UFU 118, UNILAB 14
        t = rodar([{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita",
                    "data": {"forma": "fixa", "data": "2026-11-09", "hora": "09:00"}},
                   {"tipo_evento": "sorteio_tema", "etapa_ref": "escrita", "descricao_literal": "Sorteio do ponto da prova escrita",
                    "data": {"forma": "fixa", "data": "2026-11-09", "hora": "08:00"}},
                   {"tipo_evento": "outro", "etapa_ref": "escrita", "descricao_literal": "Comparecimento obrigatório 30 minutos antes",
                    "data": {"forma": "fixa", "data": "2026-11-09", "hora": "07:30"}}],
                  dt.date(2026, 10, 25), dt.date(2026, 10, 24))  # 15 dias antes da prova
        self.assertEqual(len(t), 3)
        self.assertTrue(any("07:30" in x for x in t) and any("08:00" in x for x in t))

    def test_sorteio_sem_data_da_mesma_etapa_vai_com_a_condicao(self):  # UFV 48 e 49
        t = rodar([{"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova de Didática",
                    "data": {"forma": "fixa", "data": "2026-12-02"}},
                   {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "descricao_literal": "sorteio do ponto, presença obrigatória",
                    "data": {"forma": "relativa", "quantidade": 24, "unidade": "horas", "evento_ancora": "Prova de Didática", "sentido": "antes"}}],
                  dt.date(2026, 11, 2), dt.date(2026, 11, 1))
        self.assertEqual(len(t), 2)
        self.assertTrue(any("24 horas antes" in x for x in t))

    def test_sorteio_sem_data_nao_vai_com_outro_compromisso(self):  # rodada 2: IFMG 607, FMUSP 167
        t = rodar([{"tipo_evento": "convocacao", "etapa_ref": "escrita", "descricao_literal": "Comunicado dos locais de prova",
                    "data": {"forma": "fixa", "data": "2026-10-15"}},
                   {"tipo_evento": "sorteio_tema", "etapa_ref": "escrita", "descricao_literal": "Sorteio do tema",
                    "data": {"forma": "condicionada", "condicao_literal": "10 minutos antes do início das provas"}}],
                  dt.date(2026, 10, 13), dt.date(2026, 10, 12))
        self.assertEqual(len(t), 1)

    def test_presenca_que_ja_passou_nao_vai(self):  # rodada 2: UERJ 213, UFTM 28
        t = rodar([{"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova de aula",
                    "data": {"forma": "fixa", "data": "2026-10-29", "hora": "09:00"}},
                   {"tipo_evento": "outro", "etapa_ref": "didatica", "descricao_literal": "Comparecimento obrigatório na leitura",
                    "data": {"forma": "fixa", "data": "2026-10-26", "hora": "08:00"}}],
                  dt.date(2026, 10, 27), dt.date(2026, 10, 26))
        self.assertEqual(len(t), 1)  # a prova sai (2 dias antes); a presença de 26/10 já passou e não sai
        self.assertFalse(any("26/10" in x for x in t))

    def test_companheiro_de_outra_area_nao_entra(self):
        t = rodar([{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita", "escopo": ["01"],
                    "data": {"forma": "fixa", "data": "2026-11-09", "hora": "09:00"}},
                   {"tipo_evento": "sorteio_tema", "etapa_ref": "escrita", "descricao_literal": "Sorteio", "escopo": ["02"],
                    "data": {"forma": "fixa", "data": "2026-11-09", "hora": "08:00"}}],
                  dt.date(2026, 10, 25), dt.date(2026, 10, 24))
        self.assertEqual(len(t), 1)

    def test_janela_de_dois_dias_mostra_os_dois(self):  # UFS 08, UFRGS 08, IFMT 03
        t = rodar([{"tipo_evento": "prova", "etapa_ref": "projeto", "descricao_literal": "Prova do Projeto",
                    "data": jan("2026-11-09", "2026-11-10", "08:00", "15:00")}], dt.date(2026, 10, 25), dt.date(2026, 10, 24))
        self.assertEqual(len(t), 1)
        self.assertIn("10/11/2026", t[0])

    def test_janela_que_nao_e_prazo_nao_vira_ultimo_dia(self):  # IFSULDEMINAS 188, UFBA 06
        t = rodar([{"tipo_evento": "outro", "descricao_literal": "Prova de Desempenho Didático e Entrega dos Títulos",
                    "data": jan("2026-10-31", "2026-11-01")}], dt.date(2026, 10, 30), dt.date(2026, 10, 29))
        self.assertEqual(len(t), 1)
        self.assertNotIn("último dia", t[0])

    def test_periodo_da_prova_avisa_o_periodo_sem_data_firme(self):  # UFSM 221; antes ficava sem aviso
        t = rodar([{"tipo_evento": "prova", "descricao_literal": "Provas",
                    "data": jan("2026-11-08", "2027-02-21")}], dt.date(2026, 10, 9), dt.date(2026, 10, 8))
        self.assertEqual(len(t), 1)  # 30 dias antes do início do período
        self.assertTrue(t[0].startswith("Período provável de 08/11/2026"), t[0])  # abre frase: maiúscula
        self.assertIn("faltam 30 dias para o início do período", t[0])
        self.assertIn("não a data da sua prova", t[0])
        self.assertNotIn("é hoje", t[0])

    DIDATICA_IFMG = {"tipo_evento": "prova", "etapa_ref": "didatica",
                     "descricao_literal": "(período para) Realização da Prova de Desempenho Didático",
                     "data": jan("2027-04-19", "2027-04-29")}  # IFMG 1077: a candidata de Letras nunca era avisada

    def test_periodo_da_didatica_avisa_a_30_15_e_7_dias_do_inicio(self):  # IFMG 1077
        for hoje, falta in ((dt.date(2027, 3, 20), 30), (dt.date(2027, 4, 4), 15), (dt.date(2027, 4, 12), 7)):
            t = rodar([self.DIDATICA_IFMG], hoje, hoje - dt.timedelta(days=1))
            self.assertEqual(len(t), 1, hoje)
            self.assertIn(f"faltam {falta} dias para o início do período", t[0])
            self.assertIn("Realização da Prova de Desempenho Didático", t[0])
            self.assertNotIn("(período para)", t[0])  # o texto da data já diz que é período

    def test_periodo_da_prova_nao_avisa_nos_outros_dias(self):  # sem o aviso de 2 dias, que valeria para data marcada
        for hoje in (dt.date(2027, 3, 21), dt.date(2027, 4, 17), dt.date(2027, 4, 19), dt.date(2027, 4, 22)):
            self.assertEqual(rodar([self.DIDATICA_IFMG], hoje, hoje - dt.timedelta(days=1)), [], hoje)

    def test_periodo_da_prova_nao_leva_sorteio_sem_data(self):  # IFMG 1077: o sorteio é junto da prova objetiva, em janeiro
        t = rodar([self.DIDATICA_IFMG,
                   {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica",
                    "descricao_literal": "O sorteio do tema para a Prova de Desempenho Didático ocorrerá na mesma data de aplicação da Prova Objetiva",
                    "data": {"forma": "condicionada", "condicao_literal": "na mesma data de aplicação da Prova Objetiva"}}],
                  dt.date(2027, 4, 12), dt.date(2027, 4, 11))
        self.assertEqual(len(t), 1)
        self.assertNotIn("Prova Objetiva", t[0])

    def test_periodo_nao_avisa_quando_a_mesma_etapa_tem_dia_marcado(self):  # "só o período" seria falso
        data = {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova didática",
                "data": {"forma": "fixa", "data": "2027-04-22", "hora": "08:00"}}
        t = rodar([self.DIDATICA_IFMG, data], dt.date(2027, 4, 12), dt.date(2027, 4, 11))  # 7 dias do período
        self.assertFalse(any("período" in x for x in t), t)
        # etapa diferente não conta: a escrita tem dia, a didática continua só com o período
        escrita = dict(data, etapa_ref="escrita", descricao_literal="Prova escrita")
        t = rodar([self.DIDATICA_IFMG, escrita], dt.date(2027, 4, 12), dt.date(2027, 4, 11))
        self.assertTrue(any("início do período" in x for x in t), t)

    def test_periodo_longo_de_outro_evento_pontual_continua_sem_aviso(self):  # só a prova avisa o período
        t = rodar([{"tipo_evento": "resultado", "etapa_ref": "didatica", "descricao_literal": "Resultado",
                    "data": jan("2026-11-08", "2026-12-20")}], dt.date(2026, 11, 6), dt.date(2026, 11, 5))
        self.assertEqual(t, [])


class RetificacaoTrocaEvento(unittest.TestCase):
    """Conferência de 20/10, IFSULDEMINAS 188: o aviso da 3ª Retificação trazia a descrição antiga."""
    CAM = "documentos/x/3ª RETIFICAÇÃO.pdf"
    ANTIGO = {"id": "ev-0050", "tipo_evento": "entrega_documento", "etapa_ref": "didatica", "fase": None, "escopo": "geral",
              "estado": "substituido", "descricao_literal": "entrega do plano de aula em 4 vias assinadas, à Banca"}
    NOVO = {"id": "ev-0156", "tipo_evento": "entrega_documento", "etapa_ref": "didatica", "fase": None, "escopo": "geral",
            "estado": "vigente", "descricao_literal": "Envio do plano de aula em PDF por e-mail",
            "fonte": {"documento": CAM}}

    def test_usa_o_evento_vigente_da_mesma_retificacao(self):
        r = A.evento_vigente_da_retificacao([self.ANTIGO, self.NOVO], self.ANTIGO, self.CAM)
        self.assertEqual(r["id"], "ev-0156")
        self.assertIn("PDF", A.rotulo(r))

    def test_sem_candidato_unico_fica_o_evento_dado(self):
        outro = dict(self.NOVO, id="ev-0157")
        self.assertEqual(A.evento_vigente_da_retificacao([self.ANTIGO, self.NOVO, outro], self.ANTIGO, self.CAM)["id"], "ev-0050")
        self.assertEqual(A.evento_vigente_da_retificacao([self.ANTIGO], self.ANTIGO, self.CAM)["id"], "ev-0050")
        self.assertEqual(A.evento_vigente_da_retificacao([self.NOVO], self.NOVO, self.CAM)["id"], "ev-0156")


class RetificacaoTrocaEventoComData(unittest.TestCase):
    """Conferência de 20/11/2026, IFSULDEMINAS 188: o evento novo tem de ter a data nova da alteração."""
    CAM = "documentos/x/4ª RETIFICAÇÃO.pdf"
    AREAS = ["CDM-1", "IFS-3"]

    def ev(self, i, desc, data, estado="vigente", escopo=None, doc=None):
        return {"id": i, "tipo_evento": "recurso", "etapa_ref": None, "fase": None, "escopo": escopo or self.AREAS,
                "estado": estado, "descricao_literal": desc, "data": {"forma": "fixa", "data": data},
                "fonte": {"documento": doc or self.CAM}}

    def test_prefere_o_evento_com_a_data_nova_mesmo_ja_substituido(self):
        antigo = self.ev("ev-0137", "Recurso contra resultado PcD (antigo)", "2026-11-30", "substituido", doc="documentos/x/1ª.pdf")
        certo = self.ev("ev-0231", "Recurso contra resultado PcD e PI", "2026-11-20", "substituido")
        outro = self.ev("ev-0223", "Recurso contra o Resultado Preliminar do Concurso Público", "2026-12-29")
        r = A.evento_vigente_da_retificacao([antigo, certo, outro], antigo, self.CAM, {"forma": "fixa", "data": "2026-11-20"})
        self.assertEqual(r["id"], "ev-0231")

    def test_vigente_unico_com_outra_data_nao_empresta_o_literal(self):
        antigo = self.ev("ev-0137", "Recurso antigo", "2026-11-30", "substituido", doc="documentos/x/1ª.pdf")
        outro = self.ev("ev-0223", "Recurso contra o Resultado Preliminar do Concurso Público", "2026-12-29")
        r = A.evento_vigente_da_retificacao([antigo, outro], antigo, self.CAM, {"forma": "fixa", "data": "2026-11-20"})
        self.assertEqual(r["id"], "ev-0137")

    def test_escopo_da_alteracao_escolhe_o_evento(self):
        antigo = self.ev("ev-0208", "Recurso das áreas suspensas", "2026-11-13", "substituido",
                         escopo=["CDM-1", "IFS-1", "IFS-3"], doc="documentos/x/Com3.pdf")
        a = self.ev("ev-0213", "Recurso didática CDM-1 e IFS-3", "2026-11-20", "substituido")
        b = self.ev("ev-0214", "Recurso didática IFS-1", "2026-12-16", escopo=["IFS-1"])
        r1 = A.evento_vigente_da_retificacao([antigo, a, b], antigo, self.CAM, {"forma": "fixa", "data": "2026-11-20"}, ["IFS-3", "CDM-1"])
        r2 = A.evento_vigente_da_retificacao([antigo, a, b], antigo, self.CAM, {"forma": "fixa", "data": "2026-12-16"}, ["IFS-1"])
        self.assertEqual((r1["id"], r2["id"]), ("ev-0213", "ev-0214"))


def rodar_por_area(eventos, vagas, hoje, anterior_dia):
    """Como rodar(), com vagas, e devolve {área ou None: [textos dos agendados]}."""
    with tempfile.TemporaryDirectory() as v:
        os.makedirs(os.path.join(v, "extracoes", "t"))
        evs = [dict({"estado": "vigente", "escopo": "geral", "id": f"ev-{k:04d}"}, **e) for k, e in enumerate(eventos, 1)]
        vgs = [{"codigo": {"literal": f"Área {c}", "numero": c}, "area_conhecimento": f"Área {c}"} for c in vagas]
        with open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w") as fh:
            json.dump({"sigla": "TESTE", "eventos": evs, "vagas": vgs}, fh)
        _, _, avisos, rel, _, _ = A.executar(v, hoje, {"gerado_em": anterior_dia.isoformat(), "concursos": {}})
    out = {}
    for (_, area), its in avisos.items():
        out.setdefault(area, []).extend(x["texto"] for x in its if x["tipo"] == "agendado")
    return out, rel


ISENCAO_GERAL = {"tipo_evento": "isencao_pedido", "descricao_literal": "Pedido de isenção da taxa",
                 "data": jan("2026-09-25", "2026-10-13", None, "23:59")}
ISENCAO_PRORROGADA = {"tipo_evento": "isencao_pedido", "descricao_literal": "Pedido de isenção prorrogado (Edital 102)",
                      "escopo": ["101.3", "101.23"], "data": jan("2026-09-25", "2026-10-27", None, "23:59")}


class EscopoMaisEstreito(unittest.TestCase):
    """Regra 10 de datas-e-presenca (12/10/2026): o evento da área atingida substitui o geral para ela."""

    def test_geral_nao_chega_a_area_com_evento_proprio(self):  # UFVJM 101
        por, _ = rodar_por_area([ISENCAO_GERAL, ISENCAO_PRORROGADA], ["101.1", "101.3", "101.23"],
                                dt.date(2026, 10, 11), dt.date(2026, 10, 10))  # 2 dias antes de 13/10
        self.assertNotIn(None, por)
        self.assertTrue(any("13/10" in x for x in por["101.1"]))
        for a in ("101.3", "101.23"):
            self.assertFalse(any("13/10" in x for x in por.get(a, [])), a)

    def test_area_atingida_recebe_o_prazo_novo(self):
        por, _ = rodar_por_area([ISENCAO_GERAL, ISENCAO_PRORROGADA], ["101.1", "101.3", "101.23"],
                                dt.date(2026, 10, 25), dt.date(2026, 10, 24))  # 2 dias antes de 27/10
        self.assertTrue(any("27/10" in x for x in por["101.3"]))
        self.assertFalse(any("27/10" in x for x in por.get("101.1", [])))

    def test_sem_evento_estreito_o_geral_continua_para_todos(self):
        por, _ = rodar_por_area([ISENCAO_GERAL], ["101.1", "101.3"], dt.date(2026, 10, 11), dt.date(2026, 10, 10))
        self.assertEqual(list(por), [None])

    def test_escopo_que_nao_bate_com_as_vagas_vai_a_todos_e_ao_relatorio(self):
        por, rel = rodar_por_area([ISENCAO_GERAL, dict(ISENCAO_PRORROGADA, escopo=["Medicina Veterinária"])],
                                  ["101.1", "101.3"], dt.date(2026, 10, 11), dt.date(2026, 10, 10))
        self.assertTrue(any("13/10" in x for x in por[None]))
        self.assertEqual(len(rel["escopo_sem_vaga"]), 1)

    def test_tipo_com_varios_eventos_nao_e_substituido(self):  # dois sorteios no mesmo dia são eventos diferentes
        geral = {"tipo_evento": "sorteio_ordem", "descricao_literal": "Sorteio da ordem, presença obrigatória",
                 "data": {"forma": "fixa", "data": "2026-10-14", "hora": "08:00"}}
        area = dict(geral, escopo=["101.3"], data={"forma": "fixa", "data": "2026-10-14", "hora": "14:00"})
        por, _ = rodar_por_area([geral, area], ["101.1", "101.3"], dt.date(2026, 10, 13), dt.date(2026, 10, 12))
        self.assertTrue(any("08:00" in x for x in por[None]))


# ---------------------------------------------------------------- conferência de 13/10

def rodar_msgs(eventos, hoje, anterior_dia, vagas=(), extra=None, triagem=None, registro=None):
    """Roda o leitor num vigia falso e devolve {área ou None: texto da mensagem}, como na fila."""
    with tempfile.TemporaryDirectory() as v:
        os.makedirs(os.path.join(v, "extracoes", "t"))
        evs = [dict({"estado": "vigente", "escopo": "geral", "id": f"ev-{k:04d}"}, **e) for k, e in enumerate(eventos, 1)]
        vgs = [{"codigo": {"literal": f"Área {c}", "numero": c}, "area_conhecimento": f"Área {c}"} for c in vagas]
        conc = dict({"sigla": "TESTE", "numero_edital": "1/2026", "eventos": evs, "vagas": vgs}, **(extra or {}))
        with open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w") as fh:
            json.dump(conc, fh)
        if triagem is not None:
            with open(os.path.join(v, "extracoes", "t", "triagem-t.json"), "w") as fh:
                json.dump(triagem, fh)
        if registro is not None:
            os.makedirs(os.path.join(v, "_vigia"))
            with open(os.path.join(v, "_vigia", "registro.json"), "w") as fh:
                json.dump({"docs": registro}, fh)
        anterior = {"gerado_em": anterior_dia.isoformat(), "concursos": {}}
        if triagem is not None:
            anterior["concursos"]["t"] = {"docs": {}, "eventos": {}}
        concursos, _, avisos, _, _, _ = A.executar(v, hoje, anterior)
    c = concursos["t"]
    gerais = avisos.get(("t", None), [])
    out = {}
    for (_, area), its in avisos.items():
        out[area] = A.mensagem(c, area, its if area is None else gerais + its, hoje)
    return out


def fx(d, h=None):
    return {"forma": "fixa", "data": d, "hora": h}


def linhas(msg):
    return [l for l in msg.split("\n") if l.startswith("• ")]


class Conferencia1310Omissao(unittest.TestCase):
    """Caso A: evento de presença, eliminação ou entrega dentro da janela da mensagem não pode ficar de fora."""

    UFBA = [{"tipo_evento": "outro", "escopo": ["08"], "descricao_literal": "Sessão pública para abertura do concurso na sala da Congregação (5º andar)",
             "data": fx("2026-10-26", "08:30")},
            {"tipo_evento": "sorteio_tema", "etapa_ref": "escrita", "escopo": ["08"], "descricao_literal": "Sorteio do ponto da prova escrita",
             "data": fx("2026-10-26", "08:45")},
            {"tipo_evento": "resultado", "etapa_ref": "escrita", "escopo": ["08"],
             "descricao_literal": "Sessão pública para divulgação dos resultados da prova escrita (etapa eliminatória)",
             "data": fx("2026-10-27", "08:30")},
            {"tipo_evento": "entrega_documento", "etapa_ref": "memorial", "escopo": ["08"],
             "descricao_literal": "Entrega na Secretaria do Curriculum Vitae e de três vias do Memorial",
             "data": jan("2026-10-27", "2026-10-27", "08:50", "12:00")},
            {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["08"], "descricao_literal": "Prova didática",
             "data": jan("2026-10-27", "2026-10-28", "14:00", "17:00")}]

    def test_sessao_publica_de_abertura_e_presenca(self):  # UFBA 06, áreas 08, 11 e 37 (item 8.3.2: ausência elimina)
        e = self.UFBA[0]
        self.assertTrue(A.PRESENCA.search(e["descricao_literal"]))
        self.assertTrue(A.PRESENCA.search("Sessão pública da Congregação da EPUFBA de abertura do concurso."))
        t = rodar([dict(e, escopo="geral")], dt.date(2026, 10, 19), dt.date(2026, 10, 18))  # 7 dias antes
        self.assertEqual(len(t), 1)

    def test_mensagem_da_prova_leva_abertura_e_entrega(self):  # UFBA 06, área 08 e 37
        m = rodar_msgs(self.UFBA, dt.date(2026, 10, 12), dt.date(2026, 10, 11), vagas=["08", "11"])  # 15 dias da didática
        ls = linhas(m["08"])
        self.assertTrue(any("08:30" in l and "abertura do concurso" in l for l in ls), ls)
        self.assertTrue(any("Memorial" in l for l in ls), ls)
        # "etapa eliminatória" não é presença: o resultado não ganha comparecimento nem aviso próprio de 7, 2 e 1 dia.
        # Desde a conferência de 04/11/2026 (UERJ 234, 237 e 250), o resultado com hora marcada no mesmo dia de outro
        # compromisso da mensagem vai junto, como marco da sessão
        self.assertFalse(any("divulgação dos resultados" in l and "Comparecimento" in l for l in ls), ls)
        self.assertEqual(sum("divulgação dos resultados" in l for l in ls), 1, ls)
        self.assertLess(next(k for k, l in enumerate(ls) if "08:30" in l), next(k for k, l in enumerate(ls) if "08:45" in l))
        self.assertNotIn("11", m)  # a outra área não recebe nada

    def test_prova_sem_hora_no_dia_do_sorteio(self):  # UESC 050, área 04
        evs = [{"tipo_evento": "sorteio_ordem", "etapa_ref": "didatica", "descricao_literal": "Sorteio", "data": fx("2026-10-14", "08:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova Didática", "data": fx("2026-10-14")},
               {"tipo_evento": "prova", "etapa_ref": "projeto", "descricao_literal": "Plano de Trabalho", "data": fx("2026-10-14")},
               {"tipo_evento": "prova", "etapa_ref": "titulos", "descricao_literal": "Prova de títulos", "data": fx("2026-10-15", "08:00")}]
        ls = linhas(rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12))[None])
        self.assertEqual(len(ls), 4, ls)
        self.assertIn("Sorteio", ls[0])  # o evento sem hora vai depois do das 08:00
        self.assertIn("Prova Didática", ls[1])
        self.assertIn("Plano de Trabalho", ls[2])

    def test_prova_entre_duas_datas_avisadas(self):  # UFV 47: pulava a didática de 11/11
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova de Conhecimento", "data": fx("2026-11-09", "09:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova de Didática", "data": fx("2026-11-11")},
               {"tipo_evento": "prova", "etapa_ref": "projeto", "descricao_literal": "Prova de Defesa de Projeto", "data": fx("2026-11-12")}]
        ls = linhas(rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12))[None])  # 30 dias do projeto
        self.assertTrue(any("Didática" in l for l in ls), ls)

    def test_entrega_de_titulos_antes_dos_eventos_avisados(self):  # UFU 118, área 4
        evs = [{"tipo_evento": "entrega_documento", "etapa_ref": "titulos", "escopo": ["4"], "descricao_literal": "Entrega dos títulos",
                "data": jan("2026-10-26", "2026-10-26", "00:00", "23:59")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["4"], "descricao_literal": "Prova didática", "data": fx("2026-10-28", "08:30")}]
        ls = linhas(rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12), vagas=["4"])["4"])
        self.assertTrue(any("26/10" in l and "títulos" in l for l in ls), ls)

    def test_turma_mais_proxima_nao_some(self):  # UFTM 28, área 01: só saía a Turma 03
        evs = [{"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "escopo": ["01"], "descricao_literal": "Sorteio do tema - Turma 02; presença obrigatória",
                "data": fx("2026-10-15", "07:45")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["01"], "descricao_literal": "Apresentação da prova didática - Turma 02",
                "data": fx("2026-10-16", "08:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["01"], "descricao_literal": "Apresentação da prova didática - Turma 03",
                "data": fx("2026-10-20", "13:30")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["02"], "descricao_literal": "Apresentação de outra lotação",
                "data": fx("2026-10-16", "08:00")}]
        m = rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12), vagas=["01", "02"])
        ls = linhas(m["01"])
        self.assertTrue(any("Turma 02" in l and "07:45" in l for l in ls), ls)
        self.assertTrue(any("Turma 02" in l and "16/10" in l for l in ls), ls)
        self.assertFalse(any("outra lotação" in l for l in ls), ls)

    def test_evento_alem_da_ultima_data_nao_entra(self):  # completa só o intervalo da mensagem
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita", "data": fx("2026-10-20", "09:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova didática", "data": fx("2026-11-20", "09:00")}]
        ls = linhas(rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12))[None])
        self.assertEqual(len(ls), 1, ls)


class Conferencia1310ProvaEmDoisDias(unittest.TestCase):
    """Caso B: UNILA 204, didática em 20/10 das 14h às 18h e em 21/10 das 8h às 12h."""

    def test_aviso_traz_os_dois_periodos(self):
        lit = "Prova Didática ({}); horário de cada candidato: a ordem será definida pela entrega da prova escrita"
        evs = [{"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["01"], "descricao_literal": lit.format("20/10, das 14h às 18h"),
                "data": jan("2026-10-20", "2026-10-20", "14:00", "18:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["01"], "descricao_literal": lit.format("21/10, das 8h às 12h"),
                "data": jan("2026-10-21", "2026-10-21", "08:00", "12:00")}]
        ls = linhas(rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12), vagas=["01"])["01"])
        self.assertEqual(len(ls), 2, ls)
        self.assertIn("20/10/2026", ls[0])
        self.assertIn("21/10/2026", ls[1])
        self.assertIn("08:00", ls[1])


class Conferencia1310Textos(unittest.TestCase):
    """Caso D: textos confusos que eram do leitor."""

    def test_isencao_que_termina_amanha_vai_com_a_abertura(self):  # IFMG 1077
        evs = [{"tipo_evento": "inscricao", "descricao_literal": "Realização de Inscrição",
                "data": {"forma": "janela", "inicio": {"data": "2026-10-13"}, "fim": {"data": "2026-11-13", "hora": "18:00"}}},
               {"tipo_evento": "isencao_pedido", "descricao_literal": "Solicitações de isenção da taxa de inscrição",
                "data": jan("2026-10-13", "2026-10-14")}]
        ls = linhas(rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12))[None])
        # desde a conferência de 28/12/2026, a janela que abre hoje sai inteira, com a abertura e o fim
        self.assertTrue(any("isenção" in l and "14/10" in l and "termina amanhã" in l for l in ls), ls)

    def test_lista_do_dia_em_ordem_de_hora(self):  # UFBA 06, área 17: a consulta das 09:30 saía antes da sessão das 09:00
        evs = [{"tipo_evento": "outro", "descricao_literal": "Sessão pública da Congregação para abertura/instalação da Banca",
                "data": fx("2026-10-15", "09:00")},
               {"tipo_evento": "sorteio_tema", "etapa_ref": "escrita", "descricao_literal": "Sorteio do ponto", "data": fx("2026-10-15", "09:20")},
               {"tipo_evento": "outro", "etapa_ref": "escrita", "descricao_literal": "Consulta bibliográfica pelos candidatos (1h)",
                "data": jan("2026-10-15", "2026-10-15", "09:30", "10:30")},
               {"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Realização da Prova Escrita",
                "data": jan("2026-10-15", "2026-10-15", "10:45", "14:45")}]
        ls = linhas(rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12))[None])
        horas = [l.split("às ")[1][:5] if "às " in l else l.split("das ")[1][:5] for l in ls]
        self.assertEqual(horas, sorted(horas), ls)
        self.assertEqual(len(ls), 4, ls)

    def test_horarios_individuais_nao_viram_janela(self):  # UFRGS 08, área 12
        t = A.texto_data(jan("2026-10-20", "2026-10-20", "09:30", "16:30"), H, "prova", "defesa_producao")
        self.assertNotIn("das 09:30 às 16:30", t)
        self.assertIn("horários individuais", t)
        # prova escrita de quatro horas continua sendo uma janela única
        self.assertEqual(A.texto_data(jan("2026-10-15", "2026-10-15", "10:45", "14:45"), H, "prova", "escrita"),
                         "15/10/2026 (quinta), das 10:45 às 14:45")

    def test_titulo_generico_vem_do_arquivo(self):  # UFRGS 08, área 13: "PDF"
        cam = "documentos/t/SEI_UFRGS-8178955-Concurso-publico-docente-Resultado-da-2a-fase.pdf"
        t = A.titulo_doc(cam, {}, {cam: {"texto": "PDF (divulgado em 13/10/2026 às 07:05)"}})
        self.assertTrue(t.startswith("SEI UFRGS 8178955 Concurso publico docente Resultado da 2a fase"), t)
        self.assertIn("divulgado em 13/10/2026", t)

    def test_titulo_concatenado_vem_do_arquivo(self):  # UERJ 244 e 255
        cam = "documentos/t/edital.pdf"
        reg = {cam: {"texto": "Edital Errata Modelo de declaração para inscritos em cotas para negras/os Formulário de laudo médico"}}
        t = A.titulo_doc(cam, {}, reg, ["Modelo de declaração para inscritos em cotas para negras/os", "Formulário de laudo médico"])
        self.assertEqual(t, "Edital")
        # um texto que só contém o de outro link continua: "Novo - Enfermagem..." (UFBA 06)
        reg = {cam: {"texto": "Novo - Enfermagem no Cuidado à Saúde da Mulher"}}
        self.assertEqual(A.titulo_doc(cam, {}, reg, ["Enfermagem no Cuidado à Saúde da Mulher"]), "Novo - Enfermagem no Cuidado à Saúde da Mulher")

    def test_sessao_sem_candidato_nao_completa(self):  # UFRGS 08, área 12: avaliação de títulos, sessão não pública
        self.assertFalse(A.critico({"tipo_evento": "prova", "descricao_literal": "Sessão de Avaliação do Exame de Títulos, sessão não pública",
                                    "data": fx("2026-10-19", "13:00")}))

    def test_nota_do_vigia_sai_do_titulo(self):  # IFMT 03
        t = A.limpa_titulo("01 Pagina de arquivos do Edital 03 (edital consolidado e retificadores; nao foi possivel abrir por robots.txt)")
        self.assertNotIn("robots", t)
        self.assertIn("edital consolidado e retificadores", t)

    def test_fuso_de_mato_grosso(self):  # IFMT 03: o edital diz que vale o horário de Cuiabá
        evs = [{"tipo_evento": "sorteio_tema", "descricao_literal": "Sorteio do tema", "data": fx("2026-10-14", "14:30")}]
        m = rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12), extra={"sigla": "IFMT"})[None]
        self.assertIn("Mato Grosso", m)
        self.assertIn("Brasília", m)
        m = rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12))[None]
        self.assertNotIn("Brasília", m)

    def test_sem_url_oficial_usa_o_edital(self):  # UNILAB 14
        c = {"_triagem": [{"tipo": "edital_abertura", "url": "https://x.br/edital.pdf", "pertence": {"valor": "sim"}}]}
        self.assertEqual(A.link(c), "https://x.br/edital.pdf")
        self.assertEqual(A.link({"_triagem": []}), "site da instituição")

    def test_resultado_novo_diz_qual(self):  # UFRGS 08, área 13: "Saiu o resultado de uma etapa"
        cam = "documentos/t/resultado.pdf"
        evs = [{"tipo_evento": "resultado_final", "fase": "preliminar", "descricao_literal": "Resultado Preliminar da Segunda Fase",
                "data": fx("2026-10-13", "07:05"), "fonte": {"documento": cam}}]
        tri = [{"caminho": cam, "sha256": "a", "tipo": "resultado_etapa", "pertence": {"valor": "sim"},
                "data_publicacao": {"valor": "2026-10-13"}, "escopo": {"valor": "geral"}}]
        m = rodar_msgs(evs, dt.date(2026, 10, 13), dt.date(2026, 10, 12), triagem=tri)[None]
        self.assertIn("Saiu o resultado de uma etapa: Resultado Preliminar da Segunda Fase", m)

class RetencaoPorArea(unittest.TestCase):
    """Conferência de 20/10, UFBA 06: a retificação de uma área reteve os avisos de todas as outras."""
    def rodar(self, titulo):
        eventos = [dict(ISENCAO_GERAL, escopo=["02"], id="ev-0001", estado="vigente"),
                   dict(ISENCAO_GERAL, escopo=["26"], id="ev-0002", estado="vigente")]
        vagas = [{"codigo": {"numero": "02"}, "area_conhecimento": "Enfermagem no Cuidado à Saúde da Mulher"},
                 {"codigo": {"numero": "26"}, "area_conhecimento": "Perspectivas indígenas nas artes"}]
        with tempfile.TemporaryDirectory() as v:
            os.makedirs(os.path.join(v, "extracoes", "t"))
            os.makedirs(os.path.join(v, "_vigia"))
            with open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w") as fh:
                json.dump({"sigla": "TESTE", "eventos": eventos, "vagas": vagas}, fh)
            with open(os.path.join(v, "_vigia", "registro.json"), "w") as fh:
                json.dump({"docs": {"u": {"status": "enviado", "tipo_provavel": "retificacao", "texto": titulo,
                                          "caminho": "documentos/t/r.pdf", "primeira_vez": "2026-10-12 07:00:00",
                                          "concursos": {"t": {"texto": titulo}}}}}, fh)
            _, _, avisos, rel, _, _ = A.executar(v, dt.date(2026, 10, 11), {"gerado_em": "2026-10-10", "concursos": {}})
        out = {}
        for (_, area), its in avisos.items():
            out.setdefault(area, []).extend(x["texto"] for x in its if x["tipo"] == "agendado")
        return out, rel

    def test_so_a_area_citada_fica_retida(self):
        out, rel = self.rodar("PERSPECTIVAS INDÍGENAS NAS ARTES (RETIFICADO)")
        self.assertTrue(any("13/10" in x for x in out.get("02", [])), out)  # as outras áreas continuam recebendo
        self.assertFalse(out.get("26"), out)
        self.assertTrue(any("áreas 26" in x for x in rel["retido"]), rel["retido"])

    def test_titulo_sem_area_reconhecivel_retem_o_concurso_todo(self):
        out, rel = self.rodar("Etapa Presencial - Cronograma")
        self.assertFalse(any(out.values()), out)

    def test_areas_do_documento(self):
        n = {"02": "Enfermagem no Cuidado à Saúde da Mulher", "26": "Perspectivas indígenas nas artes"}
        self.assertEqual(A.areas_do_documento("PERSPECTIVAS INDÍGENAS NAS ARTES (RETIFICADO)", n), {"26"})
        self.assertIsNone(A.areas_do_documento("Cronograma", n))

class DocDaArea(unittest.TestCase):
    """Conferência de 20/10, UNILAB 14: o prazo de desistência de Saúde da Mulher foi anunciado às áreas 07 e 09 sob o documento de Saúde da Mulher."""
    TRI = {"a.pdf": {"tipo": "retificacao_cronograma", "escopo": {"valor": ["06"]}},
           "b.pdf": {"tipo": "retificacao_cronograma", "escopo": {"valor": ["07"]}},
           "c.pdf": {"tipo": "retificacao_cronograma", "escopo": {"valor": ["09"]}}}

    def test_area_de_fora_cita_o_proprio_documento(self):
        item = {"tipo": "data_nova", "doc": "a.pdf", "texto": "x"}
        self.assertEqual(A.doc_da_area(item, "07", {"a.pdf", "b.pdf", "c.pdf"}, self.TRI)["doc"], "b.pdf")
        self.assertEqual(A.doc_da_area(item, "06", {"a.pdf", "b.pdf", "c.pdf"}, self.TRI)["doc"], "a.pdf")

    def test_sem_documento_proprio_fica_como_esta(self):
        item = {"tipo": "data_nova", "doc": "a.pdf", "texto": "x"}
        self.assertEqual(A.doc_da_area(item, "07", {"a.pdf"}, self.TRI)["doc"], "a.pdf")
        self.assertEqual(A.doc_da_area(item, None, {"a.pdf", "b.pdf"}, self.TRI)["doc"], "a.pdf")



# ---------------------------------------------------------------- decisão de 22/10: avisos só de cota e etapa interna da comissão

def rodar_avisos(eventos, hoje, anterior_dia):
    """Como rodar(), mas devolve o concurso lido e os avisos por (concurso, área), com os itens inteiros."""
    with tempfile.TemporaryDirectory() as v:
        os.makedirs(os.path.join(v, "extracoes", "t"))
        evs = [dict({"estado": "vigente", "escopo": "geral", "id": f"ev-{k:04d}"}, **e) for k, e in enumerate(eventos, 1)]
        with open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w") as fh:
            json.dump({"sigla": "TESTE", "numero_edital": "1/2026", "eventos": evs}, fh)
        concursos, _, avisos, _, _, _ = A.executar(v, hoje, {"gerado_em": anterior_dia.isoformat(), "concursos": {}})
    return concursos, avisos


class CotaEComissao(unittest.TestCase):
    """IFMG 1077: a candidata de Letras recebia dez avisos de que não precisava, nove de heteroidentificação e
    avaliação de pessoa com deficiência (só de quem concorre por cota) e um da avaliação recursal (da comissão)."""

    LIT_COTA = "procedimentos complementares à Autodeclaração (PN, PI, PQ) e Avaliação de Equipe Multidisciplinar (PcD)"
    RESULTADO = {"tipo_evento": "resultado", "descricao_literal": "Publicação do resultado final da prova didática",
                 "data": fx("2026-10-20")}
    CONVOCACAO = {"tipo_evento": "procedimento_cotas", "fase": "convocacao",
                  "descricao_literal": "Convocação para " + LIT_COTA, "data": fx("2026-10-20")}
    HOJE, ANTES = dt.date(2026, 10, 18), dt.date(2026, 10, 17)  # faltam 2 dias

    def test_tipo_procedimento_de_cotas_e_so_cota(self):
        self.assertTrue(A.so_cota(self.CONVOCACAO))
        self.assertFalse(A.so_cota(self.RESULTADO))

    def test_acesso_a_caracterizacao_da_deficiencia_e_so_cota(self):  # UFRGS 09, conferência de 15/11/2026
        self.assertTrue(A.so_cota({"tipo_evento": "outro",
            "descricao_literal": "Acesso obrigatório ao link da webconferência com 5 (cinco) minutos de antecedência do "
                                 "início do Procedimento de Análise Documental para Caracterização da Deficiência e Entrevista"}))

    def test_titulo_caracterizacao_de_deficiencia_e_so_cota(self):  # IFSULDEMINAS 188, conferência de 01/12/2026
        self.assertTrue(A.titulo_so_cota("Caracterização de Deficiência, 188 2026, Recursal"))

    def test_recurso_de_heteroidentificacao_e_so_cota(self):  # IFMG 1077: o extrator tipou como recurso
        self.assertTrue(A.so_cota({"tipo_evento": "recurso",
                                   "descricao_literal": "Interposição de recursos contra o resultado preliminar dos " + self.LIT_COTA}))
        self.assertTrue(A.so_cota({"tipo_evento": "recurso", "descricao_literal": "Recurso contra o parecer da Banca de Heteroidentificação"}))  # UFRN 108

    def test_recurso_da_analise_das_inscricoes_na_condicao_de_pcd_e_so_cota(self):  # UFMS 137, conferência de 28/12/2026
        self.assertTrue(A.so_cota({"tipo_evento": "recurso", "descricao_literal":
            "Período de recurso do resultado preliminar do procedimento de heteroidentificação e confirmação documental "
            "PPIQ da análise das inscrições na condição de PcD."}))
        # recurso que mistura a homologação das inscrições de todos continua indo a todos
        self.assertFalse(A.so_cota({"tipo_evento": "recurso", "descricao_literal":
            "Recurso contra o indeferimento das inscrições e contra o resultado da heteroidentificação"}))

    def test_titulo_de_heteroidentificacao_sem_evento_e_so_cota(self):  # IFSULDEMINAS 188, conferência de 17/11/2026
        self.assertTrue(A.titulo_so_cota("Heteroidentificação - Edital 188 2026 - Final Heteroidentificação - Edital 188_2026 - Final.pdf"))
        self.assertTrue(A.titulo_so_cota("Heteroidentificação - Edital 188 2026 - Recursos x.pdf"))
        self.assertFalse(A.titulo_so_cota("Resultado da prova didática e da heteroidentificação.pdf"))
        self.assertFalse(A.titulo_so_cota("Resultado final.pdf"))

    def test_descricao_que_mistura_outra_etapa_vai_a_todos(self):
        # UNEB 085: memorial e heteroidentificação no mesmo aviso
        self.assertFalse(A.so_cota({"tipo_evento": "recurso",
                                    "descricao_literal": "Recursos contra o resultado preliminar da Apresentação de Memorial e da Heteroidentificação"}))
        # IFMT 03: a pontuação das provas objetivas de todos vem depois da banca de heteroidentificação
        self.assertFalse(A.so_cota({"tipo_evento": "outro", "descricao_literal":
                                    "PROVAS OBJETIVAS - PONTUAÇÃO POR CANDIDATO APÓS BANCA DE HETEROIDENTIFICAÇÃO E AVALIAÇÃO BIOPSICOSSOCIAL"}))
        # UFMS 137: lista de inscrições deferidas, com a autodeclaração no meio
        self.assertFalse(A.so_cota({"tipo_evento": "homologacao_inscricoes",
                                    "descricao_literal": "Divulgação preliminar das inscrições deferidas e do resultado da autodeclaração"}))
        self.assertFalse(A.so_cota({"tipo_evento": "inscricao", "descricao_literal": "Inscrições, com autodeclaração para as vagas reservadas"}))

    def test_inscritos_nas_vagas_e_sistema_de_inscricao_nao_misturam(self):  # IFSULDEMINAS 188, conferência de 12/11/2026
        self.assertTrue(A.so_cota({"tipo_evento": "recurso", "descricao_literal":
                                   "Recurso contra o Resultado do Procedimento de Confirmação da Autodeclaração para candidatos inscritos nas vagas para Pessoas Pretas ou Pardas"}))
        self.assertTrue(A.so_cota({"tipo_evento": "recurso", "descricao_literal":
                                   "Recursos contra o Resultado Preliminar da Confirmação Complementar à Autodeclaração de Pessoas Pretas ou Pardas, pelo sistema de inscrição, no período de 12/11/2026 a 13/11/2026"}))
        # a lista de inscrições continua sendo de todos
        self.assertFalse(A.so_cota({"tipo_evento": "recurso", "descricao_literal": "Recurso contra a lista de inscrições e o resultado da autodeclaração"}))

    def test_avaliacao_recursal_e_da_comissao(self):  # IFMG 1077 e IFMG 2026
        self.assertTrue(A.interno_da_comissao({"tipo_evento": "outro", "descricao_literal": "(período para) Avaliação recursal dos " + self.LIT_COTA}))
        self.assertTrue(A.interno_da_comissao({"tipo_evento": "outro", "descricao_literal": "(período para) Avaliação Recursal de Confirmação Complementar da Autodeclaração"}))
        self.assertFalse(A.interno_da_comissao({"tipo_evento": "recurso", "descricao_literal": "Interposição de recursos contra o resultado preliminar dos " + self.LIT_COTA}))
        self.assertFalse(A.interno_da_comissao({"tipo_evento": "outro", "descricao_literal": "Sessão de abertura da avaliação recursal pelo candidato"}))

    def test_avaliacao_recursal_nao_gera_aviso_a_ninguem(self):
        ev = {"tipo_evento": "outro", "descricao_literal": "(período para) Avaliação recursal dos " + self.LIT_COTA,
              "data": jan("2026-10-20", "2026-10-25")}
        _, avisos = rodar_avisos([ev], dt.date(2026, 10, 23), dt.date(2026, 10, 22))  # 2 dias antes do fim da janela
        self.assertEqual(sum(len(i) for i in avisos.values()), 0)
        # a mesma janela, sem ser etapa interna, avisa (confirma que o teste enxerga o aviso)
        ev2 = dict(ev, descricao_literal="(período para) Entrega do laudo complementar")
        _, avisos2 = rodar_avisos([ev2], dt.date(2026, 10, 23), dt.date(2026, 10, 22))
        self.assertGreater(sum(len(i) for i in avisos2.values()), 0)

    def test_item_so_cota_leva_a_marca(self):
        _, avisos = rodar_avisos([self.RESULTADO, self.CONVOCACAO], self.HOJE, self.ANTES)
        itens = avisos[("t", None)]
        self.assertEqual(sorted(bool(x.get("so_cota")) for x in itens if x["tipo"] == "agendado"), [False, True])

    def test_mensagem_mista_sem_cota_so_leva_o_geral(self):  # IFMG 1077: resultado da didática junto da convocação de cota
        c, avisos = rodar_avisos([self.RESULTADO, self.CONVOCACAO], self.HOJE, self.ANTES)
        itens = avisos[("t", None)]
        ls = linhas(A.mensagem(c["t"], None, itens, self.HOJE))
        self.assertEqual(len(ls), 1, ls)
        self.assertIn("resultado final", ls[0])
        self.assertNotIn("Autodeclaração", "\n".join(ls))

    def test_mensagem_mista_com_cota_leva_os_dois(self):
        c, avisos = rodar_avisos([self.RESULTADO, self.CONVOCACAO], self.HOJE, self.ANTES)
        ls = linhas(A.mensagem(c["t"], None, avisos[("t", None)], self.HOJE, cota=True))
        self.assertEqual(len(ls), 2, ls)
        self.assertTrue(any("Autodeclaração" in l for l in ls))

    def test_aviso_so_de_cota_nao_chega_a_quem_nao_marcou(self):
        c, avisos = rodar_avisos([self.CONVOCACAO], self.HOJE, self.ANTES)
        itens = avisos[("t", None)]
        self.assertEqual(A.itens_do_publico(itens, False), [])
        self.assertEqual(len(A.itens_do_publico(itens, True)), 1)
        self.assertIsNone(A.mensagem_do_perfil(c["t"], None, itens, self.HOJE, {"id": "p1", "cota": False}))
        self.assertIsNone(A.mensagem_do_perfil(c["t"], None, itens, self.HOJE, {"id": "p2"}))  # sem o campo, conta como sem cota
        self.assertIn("Autodeclaração", A.mensagem_do_perfil(c["t"], None, itens, self.HOJE, {"id": "p3", "cota": True}))

    def test_modalidade_de_cota(self):  # pedido do Samuel em 10/12/2026 (seção 16): heteroidentificação e PcD têm datas próprias
        self.assertEqual(A.modalidades_cota("Procedimento de Heteroidentificação"), ["negros"])
        self.assertEqual(A.modalidades_cota("Avaliação biopsicossocial da deficiência"), ["pcd"])
        self.assertEqual(A.modalidades_cota("convocação de PP, PI e PQ"), ["indigenas", "negros", "quilombolas"])
        self.assertEqual(A.modalidades_cota("confirmação complementar à autodeclaração"), ["indigenas", "negros", "quilombolas"])
        self.assertEqual(A.modalidades_cota("procedimentos complementares à Autodeclaração (PN, PI, PQ) e Avaliação de "
                                            "Equipe Multidisciplinar (PcD)"), ["indigenas", "negros", "pcd", "quilombolas"])  # IFMG 1077
        self.assertEqual(A.modalidades_cota("Divulgação do resultado preliminar da Verificação Documental."), [])
        hetero = {"so_cota": True, "texto": "13/12: Procedimento de heteroidentificação"}
        pcd = {"so_cota": True, "texto": "14/12: Avaliação biopsicossocial"}
        geral = {"so_cota": True, "texto": "15/12: Verificação documental"}
        todos = {"texto": "16/12: Prova escrita"}
        itens = [hetero, pcd, geral, todos]
        self.assertEqual(A.itens_do_publico(itens, ["pcd"]), [pcd, geral, todos])
        self.assertEqual(A.itens_do_publico(itens, ["negros"]), [hetero, geral, todos])
        self.assertEqual(A.itens_do_publico(itens, ["negros", "pcd"]), itens)
        self.assertEqual(A.itens_do_publico(itens, True), itens)
        self.assertEqual(A.itens_do_publico(itens, []), [todos])
        self.assertEqual(A.publico_do_perfil({"cota": True, "cotas": ["pcd"]}), ["pcd"])
        self.assertIs(A.publico_do_perfil({"cota": True}), True)

    def test_perfil_recebe_a_mensagem_do_seu_publico(self):
        c, avisos = rodar_avisos([self.RESULTADO, self.CONVOCACAO], self.HOJE, self.ANTES)
        itens = avisos[("t", None)]
        sem = A.mensagem_do_perfil(c["t"], None, itens, self.HOJE, {"cota": False})
        com = A.mensagem_do_perfil(c["t"], None, itens, self.HOJE, {"cota": True})
        self.assertNotIn("Autodeclaração", sem)
        self.assertIn("resultado final", sem)
        self.assertIn("Autodeclaração", com)
        self.assertIn("resultado final", com)

    def test_fila_separa_os_dois_publicos(self):
        c, avisos = rodar_avisos([self.RESULTADO, self.CONVOCACAO], self.HOJE, self.ANTES)
        fila, total = A.montar_fila(c, avisos, self.HOJE, False)
        self.assertEqual(total, 2)
        self.assertIn("quem não marcou cota", fila)
        self.assertIn("quem marcou cota, no lugar da outra", fila)

    def test_fila_com_so_cota_gera_uma_mensagem_so_para_quem_marcou(self):
        c, avisos = rodar_avisos([self.CONVOCACAO], self.HOJE, self.ANTES)
        fila, total = A.montar_fila(c, avisos, self.HOJE, False)
        self.assertEqual(total, 1)
        self.assertIn("só quem marcou cota", fila)
        self.assertNotIn("quem não marcou cota", fila)

    def test_fila_sem_cota_continua_como_antes(self):
        c, avisos = rodar_avisos([self.RESULTADO], self.HOJE, self.ANTES)
        fila, total = A.montar_fila(c, avisos, self.HOJE, False)
        self.assertEqual(total, 1)
        self.assertNotIn("marcou cota", fila)

    def test_perfis_de_ensaio_tem_os_dois_publicos(self):
        perfis = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "perfis-ensaio.json"), encoding="utf-8"))
        self.assertTrue(all("cota" in p for p in perfis))
        self.assertEqual({p["cota"] for p in perfis}, {True, False})


# ---------------------------------------------------------------- decisão de 22/10: um aviso só para resultado

class ResultadoUmAviso(unittest.TestCase):
    """IFMG 1077: a candidata recebia dois avisos por publicação de resultado, dois dias antes e no dia.
    Decisão do Samuel: um só, dois dias antes, para o resultado de etapa e para a homologação de inscrições."""

    def evento(self, tipo, dia, **extra):
        return dict({"tipo_evento": tipo, "descricao_literal": "Publicação do resultado preliminar da prova objetiva",
                     "data": fx(dia)}, **extra)

    def test_resultado_avisa_dois_dias_antes(self):
        t = rodar([self.evento("resultado", "2027-02-12", etapa_ref="objetiva", fase="preliminar")],
                  dt.date(2027, 2, 10), dt.date(2027, 2, 9))
        self.assertEqual(len(t), 1, t)
        self.assertIn("faltam 2 dias", t[0])

    def test_resultado_nao_avisa_de_novo_no_dia(self):
        for tipo in ("resultado", "homologacao_inscricoes"):
            t = rodar([self.evento(tipo, "2027-02-12", etapa_ref="objetiva", fase="preliminar")],
                      dt.date(2027, 2, 12), dt.date(2027, 2, 11))
            self.assertEqual(t, [], (tipo, t))

    def test_resultado_final_e_homologacao_dois_dias_antes(self):
        t = rodar([self.evento("homologacao_inscricoes", "2026-11-23", fase="final")], dt.date(2026, 11, 21), dt.date(2026, 11, 20))
        self.assertEqual(len(t), 1, t)

    def test_resultado_de_segunda_avisa_no_domingo(self):  # dois dias antes cai no sábado, sem rodada: sai no domingo
        t = rodar([self.evento("resultado", "2026-11-16", etapa_ref="objetiva", fase="preliminar")],
                  dt.date(2026, 11, 15), dt.date(2026, 11, 13))
        self.assertEqual(len(t), 1, t)
        self.assertIn("amanhã", t[0])

    def test_resultado_com_hora_de_manha_continua_com_o_aviso(self):  # UERJ 213, UFBA 06: o do dia nunca saía
        ev = dict(self.evento("resultado", "2026-10-29"), data=fx("2026-10-29", "09:00"))
        t = rodar([ev], dt.date(2026, 10, 27), dt.date(2026, 10, 26))
        self.assertEqual(len(t), 1, t)

    def test_resultado_final_do_concurso_continua_no_dia(self):  # já era um aviso só, e a regra não o toca
        ev = self.evento("resultado_final", "2027-06-18", fase="final")
        self.assertEqual(len(rodar([ev], dt.date(2027, 6, 18), dt.date(2027, 6, 17))), 1)
        self.assertEqual(rodar([ev], dt.date(2027, 6, 16), dt.date(2027, 6, 15)), [])

    def test_prazo_de_recurso_continua_avisando_a_abertura(self):  # o recurso tem aviso próprio, por isso o do resultado basta
        ev = {"tipo_evento": "recurso", "etapa_ref": "objetiva",
              "descricao_literal": "Interposição de recursos contra o resultado preliminar da prova objetiva",
              "data": jan("2027-02-15", "2027-02-16")}
        t = rodar([ev], dt.date(2027, 2, 15), dt.date(2027, 2, 14))  # a abertura e o último dia, que acaba amanhã
        # desde a conferência de 28/12/2026 (UFMS 137), a abertura e o fim da mesma janela saem numa linha só
        self.assertEqual(len(t), 1, t)
        self.assertTrue(t[0].endswith("(abre hoje; termina amanhã)"), t)


class RotulosETitulosLimpos(unittest.TestCase):
    """Ponto 3 do lançamento (22/10/2026): rótulo cru do edital e título de documento sem sentido não chegam ao aluno.
    Medido sobre os 183 concursos ativos do vigia: cada padrão tem uma regra no leitor e não é remendo de concurso."""

    def test_periodo_para_solto_sai_do_rotulo(self):  # IFMG 1077 e IFMG 2026
        r = A.rotulo({"tipo_evento": "prova", "descricao_literal": "(período para) Realização da Prova de Desempenho Didático"})
        self.assertEqual(r, "Realização da Prova de Desempenho Didático")

    def test_periodo_para_sai_tambem_de_outros_eventos_e_o_conteudo_fica(self):  # IFMG 1077, procedimentos de cota
        r = A.rotulo({"tipo_evento": "procedimento_cotas",
                      "descricao_literal": "(período para) Realização dos procedimentos Complementares à Autodeclaração (PN, PI, PQ)"})
        self.assertEqual(r, "Realização dos procedimentos Complementares à Autodeclaração (PN, PI, PQ)")

    def test_parentese_com_conteudo_nao_e_rotulo_solto(self):
        r = A.rotulo({"tipo_evento": "outro", "descricao_literal": "(período de inscrição) Entrega da documentação"})
        self.assertTrue(r.startswith("(período de inscrição)"), r)
        r = A.rotulo({"tipo_evento": "outro", "descricao_literal": "Comparecimento obrigatório às 08:30 (a partir das 9h)"})
        self.assertTrue(r.endswith("(a partir das 9h)"), r)

    def test_a_partir_do_dia_sem_data_sai_do_fim(self):  # UFLA 127
        r = A.rotulo({"tipo_evento": "resultado", "descricao_literal": "Resultado das solicitações de condições especiais (a partir do dia)"})
        self.assertEqual(r, "Resultado das solicitações de condições especiais")

    def test_marca_de_previsao_continua(self):  # a regra de 12/10 não pode sumir junto
        r = A.rotulo({"tipo_evento": "outro", "descricao_literal": "Publicação do edital no DOU (datas prováveis)"})
        self.assertTrue(r.endswith("(datas prováveis)"), r)

    def test_tipo_sem_literal_nao_mostra_o_nome_interno(self):  # IFSULDEMINAS 188, UEMA
        for tipo, esperado in (("procedimento_cotas", "Procedimento de cotas"), ("impugnacao_edital", "Impugnação ao edital"),
                               ("impugnacao_banca_resultado", "Resultado da impugnação da banca"), ("outro", "Outra data do cronograma")):
            self.assertEqual(A.rotulo({"tipo_evento": tipo}), esperado)

    def test_todo_tipo_do_cadastro_tem_nome(self):
        for tipo in ("publicacao_edital", "procedimento_cotas", "impugnacao_banca", "impugnacao_edital", "impugnacao_edital_resultado",
                     "impugnacao_banca_resultado", "atendimento_especial_resultado", "sorteio_reserva", "suspensao", "retomada",
                     "cancelamento", "confinamento", "outro"):
            self.assertIn(tipo, A.NOME_EVENTO)
            self.assertNotIn("_", A.nome_evento({"tipo_evento": tipo}))

    def test_literal_da_alteracao_vem_do_texto_da_retificacao(self):  # IFSULDEMINAS 188: "Outro: era 14/09, agora é 09/11"
        alt = {"onde_se_le": "Publicação do Gabarito Preliminar da Prova Objetiva | 14/09/2026",
               "leia_se": "Publicação do Gabarito Preliminar da Prova Objetiva | 09/11/2026"}
        self.assertEqual(A.literal_da_alteracao(alt), "Publicação do Gabarito Preliminar da Prova Objetiva")
        self.assertIsNone(A.literal_da_alteracao({"onde_se_le": "14/09/2026", "leia_se": "09/11/2026"}))
        self.assertIsNone(A.literal_da_alteracao({}))

    def test_aviso_de_mudanca_usa_o_texto_da_retificacao(self):  # IFSULDEMINAS 188, retificação de 08/10
        cam = "documentos/t/3ª Retificação.pdf"
        alt = {"documento": {"caminho": cam}, "data_publicacao": "2026-10-08",
               "evento_afetado": {"evento_id": "ev-9999", "tipo_evento": "outro", "etapa_ref": "objetiva", "escopo": "geral"},
               "valor_anterior": fx("2026-11-14"), "valor_novo": fx("2026-11-20"),
               "onde_se_le": "Publicação do Gabarito Preliminar da Prova Objetiva | 14/11/2026",
               "leia_se": "Publicação do Gabarito Preliminar da Prova Objetiva | 20/11/2026"}
        triagem = [{"caminho": cam, "sha256": "a", "tipo": "retificacao", "pertence": {"valor": "sim"},
                    "data_publicacao": {"valor": "2026-10-10"}, "escopo": {"valor": "geral"}}]
        msgs = rodar_msgs([], dt.date(2026, 10, 12), dt.date(2026, 10, 11), extra={"alteracoes": [alt]}, triagem=triagem)
        t = "\n".join(msgs.values())
        self.assertIn("Publicação do Gabarito Preliminar da Prova Objetiva: era", t)
        self.assertNotIn("Outro:", t)

    def test_download_do_portal_sai_do_titulo(self):  # USP FM 152
        self.assertEqual(A.limpa_titulo("Formulário para solicitação de segunda via de diploma Download"),
                         "Formulário para solicitação de segunda via de diploma")
        self.assertEqual(A.limpa_titulo("Documentos necessário para solicitação de diploma Download / Portaria GR Nº 7137"),
                         "Documentos necessário para solicitação de diploma / Portaria GR Nº 7137")

    def test_fazer_download_do_ifsuldeminas_188_fica_limpo(self):  # conferência pedida em 22/10: a limpeza de 11/10 resolve
        self.assertEqual(A.limpa_titulo("Fazer download deste arquivo (Edital Complementar.pdf)"), "Edital Complementar")
        self.assertEqual(A.limpa_titulo("Fazer download deste arquivo (DOU de hoje.pdf)", dt.date(2026, 10, 5)), "DOU de 05/10/2026")
        self.assertEqual(A.limpa_titulo("Fazer download deste arquivo (Edital 188_2026_Justificativas_Gabaritos_Preliminares_1117 (PEBTT).pdf)"),
                         "Edital 188 2026 Justificativas Gabaritos Preliminares 1117 (PEBTT)")

    def test_extensao_no_meio_e_copia_do_navegador_saem(self):  # IFSULDEMINAS 188
        t = A.limpa_titulo("Fazer download deste arquivo (Notas_Preliminares_TO_1117_para cliente.xlsx - Resultado Final - Publicação (1).pdf)")
        self.assertEqual(t, "Notas Preliminares TO 1117 para cliente - Resultado Final - Publicação")

    def test_titulo_que_e_o_endereco_vem_da_triagem_ou_do_arquivo(self):  # UNIFESP 365, UFMG 1949
        cam = "documentos/t/https---www.google.com-url-q=https.pdf"
        reg = {cam: {"texto": "https://www.google.com/url?q=https"}}
        tri = {cam: {"numero_literal": {"valor": "Edital de convocação para o procedimento de heteroidentificação"}}}
        self.assertEqual(A.titulo_doc(cam, tri, reg), "Edital de convocação para o procedimento de heteroidentificação")
        cam2 = "documentos/t/Termo-de-Consentimento-para-Tratamento-de-Dados.pdf"
        t = A.titulo_doc(cam2, {}, {cam2: {"texto": "https://intranet.exemplo.br/modelos/Termo-de-Consentimento-para-Tratamento-de-Dados"}})
        self.assertEqual(t, "Termo de Consentimento para Tratamento de Dados")

    def test_titulo_so_numero_vem_da_triagem(self):  # IFSULDEMINAS 188: "188 (1).pdf"
        cam = "documentos/t/188 (1).pdf"
        reg = {cam: {"texto": "Fazer download deste arquivo (188 (1).pdf)"}}
        tri = {cam: {"numero_literal": {"valor": "Gabaritos Preliminares"}}}
        self.assertEqual(A.titulo_doc(cam, tri, reg), "Gabaritos Preliminares")

    def test_bloco_de_links_repetido_em_tres_arquivos_vem_do_arquivo(self):  # UERJ 213: edital e anexos com o mesmo texto
        bloco = "Edital Anexo 1 Anexo V - Termo de Autodeclaração de cota de indígena Anexo 2 Anexo VI - Formulário de laudo médico"
        cam = "documentos/t/anexo1.pdf"
        self.assertEqual(A.titulo_doc(cam, {}, {cam: {"texto": bloco}}, [bloco, bloco, bloco], 3), "Anexo 1")
        # o mesmo arquivo em duas páginas não é bloco: com conteúdo igual, o texto continua
        self.assertEqual(A.titulo_doc(cam, {}, {cam: {"texto": bloco}}, [bloco, bloco, bloco], 0), bloco)

    def test_texto_repetido_com_nome_de_arquivo_ilegivel_continua(self):  # UFC 48: o arquivo é um código gerado
        cam = "documentos/t/0b9bdfbc-963e-4fb9-98f4-314359abab74.pdf"
        txt = "Parecer do recurso contra o gabarito preliminar - Língua portuguesa"
        self.assertEqual(A.titulo_doc(cam, {}, {cam: {"texto": txt}}, [txt, txt, txt], 3), txt)

    def test_nome_do_arquivo_sem_codigo_gerado(self):  # UERJ 213: "edital-994f60f6.pdf", "anexo1.pdf"
        self.assertEqual(A.titulo_do_arquivo("documentos/uerj-2026/edital-994f60f6.pdf"), "Edital")
        self.assertEqual(A.titulo_do_arquivo("documentos/uerj-2026/anexo1.pdf"), "Anexo 1")
        self.assertEqual(A.titulo_do_arquivo("documentos/t/SEI_UFRGS-8178955-Resultado-da-2a-fase.pdf"), "SEI UFRGS 8178955 Resultado da 2a fase")


class TextoLongoDoSorteioEDosPortoes(unittest.TestCase):
    """Ponto 3 do lançamento, corte aprovado pelo Samuel em 22/10/2026: o aviso da prova objetiva do IFMG 1077 levava
    o sorteio da dissertativa com a expressão de tempo repetida e os portões cortados no meio da frase."""
    PORTOES = ("Fechamento dos portões às 07h45, 15 (quinze) minutos antes do início das provas; em nenhuma hipótese as pessoas "
               "candidatas poderão acessar os locais de prova após o fechamento dos portões")
    SORTEIO = ("O sorteio do tema para a Prova Dissertativa-Argumentativa será realizado 10 minutos antes do início de aplicação das provas")
    QUANDO = "10 minutos antes do início de aplicação das provas"

    def test_portoes_ficam_com_o_horario_e_a_consequencia(self):
        self.assertEqual(A.rotulo({"tipo_evento": "outro", "descricao_literal": self.PORTOES}),
                         "Fechamento dos portões às 07h45, 15 (quinze) minutos antes do início das provas; depois disso não se entra")

    def test_portoes_sem_regra_de_acesso_na_parte_cortada_so_perdem_a_parte(self):
        r = A.rotulo({"tipo_evento": "outro", "descricao_literal": "Fechamento dos portões às 07h45; leve documento com foto e caneta preta"})
        self.assertEqual(r, "Fechamento dos portões às 07h45")

    def test_portoes_sem_ponto_e_virgula_ficam_como_estavam(self):  # UFERSA 030
        lit = "Fechamento dos portões dos locais de aplicação da Prova Escrita, impreterivelmente, às 08h00min"
        self.assertEqual(A.rotulo({"tipo_evento": "outro", "descricao_literal": lit}), lit)

    def test_outro_evento_com_ponto_e_virgula_nao_e_cortado(self):
        lit = "Sorteio do ponto; imediatamente após o sorteio, início da prova escrita"
        self.assertEqual(A.rotulo({"tipo_evento": "sorteio_tema", "descricao_literal": lit}), lit)

    def test_tempo_repetido_no_fim_do_rotulo_sai(self):
        self.assertEqual(A.sem_tempo_repetido(self.SORTEIO, self.QUANDO), "O sorteio do tema para a Prova Dissertativa-Argumentativa")

    def test_tempo_que_nao_se_repete_fica(self):
        self.assertEqual(A.sem_tempo_repetido("Sorteio do ponto da prova escrita", "30/11/2026 (segunda), às 09:00"),
                         "Sorteio do ponto da prova escrita")
        self.assertEqual(A.sem_tempo_repetido("Sorteio 10 minutos antes do início das provas e entrega do código", self.QUANDO),
                         "Sorteio 10 minutos antes do início das provas e entrega do código")

    def test_nao_deixa_o_rotulo_vazio(self):
        self.assertEqual(A.sem_tempo_repetido(self.QUANDO, self.QUANDO), self.QUANDO)

    def test_aviso_da_prova_objetiva_do_ifmg_sai_curto(self):  # IFMG 1077, 17/01/2027
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Realização das Provas Objetiva e Dissertativa",
                "data": fx("2027-01-24")},
               {"tipo_evento": "sorteio_tema", "etapa_ref": "escrita", "descricao_literal": self.SORTEIO,
                "data": {"forma": "condicionada", "condicao_literal": self.QUANDO}},
               {"tipo_evento": "outro", "descricao_literal": self.PORTOES, "data": fx("2027-01-24", "07:45")}]
        t = rodar_msgs(evs, dt.date(2027, 1, 17), dt.date(2027, 1, 16))[None]
        # 25/12/2026: a linha passou a trazer a data e a hora (portões às 07h45, 15 minutos antes do início: provas às 08:00)
        self.assertIn("• 24/01/2027 (domingo), às 07:50: O sorteio do tema para a Prova Dissertativa-Argumentativa, 10 minutos antes do "
                      "início de aplicação das provas, que é às 08:00 (faltam 7 dias)", t)
        self.assertIn("Fechamento dos portões às 07h45, 15 (quinze) minutos antes do início das provas; depois disso não se entra (faltam 7 dias)", t)
        self.assertNotIn("será realizado", t)
        self.assertNotIn("...", t)


# ---------------------------------------------------------------- conferência dos alertas de 27/10/2026

class PrazoRelativoComAncoraDatada(unittest.TestCase):
    """UFTM 28 (títulos até 24 horas depois do resultado da didática) e UFRGS 09 (título e resumo até 4 dias antes do
    Ato de Instalação): prazo relativo cuja âncora já tem data fixa sai com a data, dizendo que é a conta do edital."""
    RES = {"tipo_evento": "resultado", "etapa_ref": "didatica", "fase": "preliminar",
           "descricao_literal": "Divulgação do resultado da prova didática", "data": fx("2026-10-27", "17:00")}
    TIT = {"tipo_evento": "entrega_documento", "etapa_ref": "titulos", "descricao_literal": "Anexar os títulos em até 24 horas",
           "data": {"forma": "relativa", "quantidade": 24, "unidade": "horas", "evento_ancora": "resultado (didatica)", "sentido": "apos"}}

    def test_conta_em_horas_vira_limite_com_hora(self):
        d, cobre = A.resolver_relativas([dict(self.RES, id="ev-0001", estado="vigente", escopo=["02"]),
                                         dict(self.TIT, id="ev-0002", estado="vigente", escopo="geral")], {"02": "x"}, H)
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0]["data"]["data"], "2026-10-28")
        self.assertEqual(d[0]["data"]["hora"], "17:00")
        self.assertEqual(d[0]["escopo"], ["02"])
        t = A.texto_ev(d[0], H)
        self.assertTrue(t.startswith("até 28/10/2026 (quarta), 17:00"), t)
        self.assertIn("conta do edital: 24 horas depois do resultado preliminar da prova didática", t)

    def test_mensagem_da_vespera_leva_o_prazo(self):
        m = rodar_msgs([dict(self.RES, escopo=["02"]), self.TIT], dt.date(2026, 10, 27), dt.date(2026, 10, 26), vagas=["02"], triagem=[])
        self.assertIn("28/10/2026 (quarta), até 17:00: último dia: Anexar os títulos em até 24 horas; conta do edital: 24 horas depois do "
                      "resultado preliminar da prova didática, em 27/10/2026 (terça), às 17:00 (é amanhã)", m["02"])

    def test_dias_antes_de_evento_pelo_id_com_23h59(self):
        inst = {"id": "ev-0192", "estado": "vigente", "escopo": ["05"], "tipo_evento": "outro",
                "descricao_literal": "Ato de Instalação do Concurso (art. 21), sessão obrigatória", "data": fx("2026-11-16", "08:00")}
        env = {"id": "ev-0191", "estado": "vigente", "escopo": ["05"], "tipo_evento": "entrega_documento",
               "descricao_literal": "Envio do Título e Resumo da Prova, com término às 23h59min do último dia do prazo",
               "data": {"forma": "relativa", "quantidade": 4, "unidade": "dias_corridos", "sentido": "antes",
                        "evento_ancora": "início do concurso, no Ato de Instalação (outro, ev-0192)"}}
        d, _ = A.resolver_relativas([inst, env], {"05": "x"}, H)
        self.assertEqual((d[0]["data"]["data"], d[0]["data"]["hora"]), ("2026-11-12", "23:59"))
        self.assertIn("4 dias antes do evento “Ato de Instalação do Concurso”", d[0]["_conta"])

    def test_sem_conta_quando_nao_ha_certeza(self):
        base = [dict(self.RES, id="ev-0001", estado="vigente", escopo="geral"),
                dict(self.RES, id="ev-0003", estado="vigente", escopo="geral", data=fx("2026-10-29", "17:00"))]
        d, _ = A.resolver_relativas(base + [dict(self.TIT, id="ev-0002", estado="vigente", escopo="geral")], {}, H)
        self.assertEqual(d, [])  # duas datas da âncora
        uteis = dict(self.TIT, id="ev-0002", estado="vigente", escopo="geral",
                     data=dict(self.TIT["data"], unidade="dias_uteis", quantidade=2))
        self.assertEqual(A.resolver_relativas(base[:1] + [uteis], {}, H)[0], [])  # dia útil depende de feriado
        sessao = dict(self.TIT, id="ev-0002", estado="vigente", escopo="geral",
                      data=dict(self.TIT["data"], evento_ancora="confinamento (didatica)", sentido="antes", quantidade=1))
        conf = {"id": "ev-0009", "estado": "vigente", "escopo": "geral", "tipo_evento": "confinamento", "descricao_literal": "Confinamento",
                "data": fx("2026-10-30", "08:00")}
        self.assertEqual(A.resolver_relativas([conf, sessao], {}, H)[0], [])  # sessão por turma: só com o id
        self.assertIsNone(A.ancora_de("publicação do resultado (procedimento_cotas, pcd)"))

    def test_data_calculada_nova_avisa_uma_vez(self):
        inst = {"tipo_evento": "outro", "escopo": ["07"], "id": "ev-0100",
                "descricao_literal": "Ato de Instalação do Concurso", "data": fx("2026-11-03", "12:30")}
        env = {"tipo_evento": "entrega_documento", "escopo": ["07"], "descricao_literal": "Envio do Título e Resumo, até 23h59",
               "data": {"forma": "relativa", "quantidade": 4, "unidade": "dias_corridos", "sentido": "antes",
                        "evento_ancora": "início do concurso (outro, ev-0100)"}}
        m = rodar_msgs([inst, env], dt.date(2026, 10, 28), dt.date(2026, 10, 27), vagas=["07"], triagem=[])
        self.assertIn("30/10/2026 (sexta), até 23:59: último dia: Envio do Título e Resumo, até 23h59; conta do edital: 4 dias antes do "
                      "evento “Ato de Instalação do Concurso”, em 03/11/2026 (terça), às 12:30 (faltam 2 dias)", m["07"])


class Conferencia2710(unittest.TestCase):
    def test_sessao_nao_publica_fica_fora_do_documento_novo(self):  # UFRGS 09, Direito
        tri = [{"sha256": "x", "caminho": "d.pdf", "tipo": "cronograma", "data_publicacao": {"valor": "2026-10-22"}}]
        evs = [{"tipo_evento": "prova", "etapa_ref": "titulos", "descricao_literal": "Sessão de Avaliação do Exame de Títulos, sessão não pública",
                "data": fx("2026-11-30", "18:10"), "fonte": {"documento": "d.pdf"}},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Sessão da Prova Didática, pública",
                "data": fx("2026-11-30", "07:30"), "fonte": {"documento": "d.pdf"}}]
        m = rodar_msgs(evs, dt.date(2026, 10, 27), dt.date(2026, 10, 26), triagem=tri)[None]
        self.assertIn("Sessão da Prova Didática", m)
        self.assertNotIn("não pública", m)

    def test_cronograma_de_provas_ja_feitas_nao_e_noticia(self):  # UFBA 06, Eletrotécnica
        tri = [{"sha256": "x", "caminho": "c.pdf", "tipo": "cronograma", "data_publicacao": {"valor": "2026-10-21"}}]
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita", "data": fx("2026-10-20"),
                "fonte": {"documento": "c.pdf"}}]
        m = rodar_msgs(evs, dt.date(2026, 10, 27), dt.date(2026, 10, 26), triagem=tri)
        self.assertFalse(any("Saiu o cronograma" in x for x in m.values()), m)

    def test_relacao_provisoria_nao_e_resultado_final(self):  # UNILA 204, área 03
        tri = [{"sha256": "x", "caminho": "resultado_provisorio_22-10-2026.pdf", "tipo": "resultado_final", "data_publicacao": {"valor": "2026-10-23"}}]
        m = rodar_msgs([], dt.date(2026, 10, 27), dt.date(2026, 10, 26), triagem=tri)[None]
        self.assertIn("Saiu o resultado provisório", m)
        self.assertNotIn("resultado final", m)

    def test_resultado_final_no_dia_do_preliminar_e_provisorio(self):
        tri = [{"sha256": "x", "caminho": "planilha.pdf", "tipo": "resultado_final", "data_publicacao": {"valor": "2026-10-23"}}]
        evs = [{"tipo_evento": "resultado_final", "fase": "preliminar", "descricao_literal": "Divulgação do Resultado Provisório",
                "data": fx("2026-10-23")}]
        m = rodar_msgs(evs, dt.date(2026, 10, 27), dt.date(2026, 10, 26), triagem=tri)[None]
        self.assertIn("Saiu o resultado provisório", m)

    def test_lista_da_vaga_especial_e_so_cota(self):  # IFMG 607
        cam = "lista-pn.pdf"
        tri = [{"sha256": "x", "caminho": cam, "tipo": "homologados_final", "data_publicacao": {"valor": "2026-10-22"}}]
        reg = {"u": {"caminho": cam, "status": "enviado", "primeira_vez": "2026-10-23 07:00:00",
                     "texto": "22/10/2026 LISTA DE INSCRITOS PARA PARTICIPAR DA VAGA ESPECIAL PARA PESSOAS NEGRAS - PN", "concursos": {"t": {}}}}
        with tempfile.TemporaryDirectory() as v:
            os.makedirs(os.path.join(v, "extracoes", "t")); os.makedirs(os.path.join(v, "_vigia"))
            json.dump({"sigla": "TESTE", "eventos": []}, open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w"))
            json.dump(tri, open(os.path.join(v, "extracoes", "t", "triagem-t.json"), "w"))
            json.dump({"docs": reg}, open(os.path.join(v, "_vigia", "registro.json"), "w"))
            _, _, avisos, _, _, _ = A.executar(v, dt.date(2026, 10, 27), {"gerado_em": "2026-10-26", "concursos": {"t": {"docs": {}, "eventos": {}}}})
        its = avisos[("t", None)]
        self.assertEqual([x["texto"] for x in its], ["saiu uma lista de inscritos para as vagas reservadas"])
        self.assertTrue(its[0].get("so_cota"))

    def test_link_edital_de_abertura_em_outro_documento(self):  # UFMG 1638
        tri = {"c.pdf": {"tipo": "convocacao", "numero_literal": {"valor": "Edital nº 2261/2026"}}}
        reg = {"c.pdf": {"texto": "Edital de Abertura do Concurso"}}
        self.assertEqual(A.titulo_doc("c.pdf", tri, reg), "Edital nº 2261/2026")
        tri2 = {"e.pdf": {"tipo": "edital_abertura", "numero_literal": {"valor": "Edital nº 1638"}}}
        self.assertEqual(A.titulo_doc("e.pdf", tri2, {"e.pdf": {"texto": "Edital de Abertura do Concurso"}}), "Edital de Abertura do Concurso")

    def test_fuso_pelo_que_o_edital_diz(self):  # IFMT 03, item 1.7
        c = {"eventos": [{"descricao_literal": "Recurso. Horário de Cuiabá (MT): pelo item 1.7 do edital, toda menção de horário"}]}
        self.assertEqual(A.referencia_horaria(c), "local")
        self.assertEqual(A.referencia_horaria({"eventos": [{"descricao_literal": "início às 9h, horário oficial de Brasília"}]}), "brasilia")
        self.assertIsNone(A.referencia_horaria({"eventos": []}))

    def test_retencao_de_uma_area_nao_tira_o_complemento_das_outras(self):  # UFBA 06, área 19
        evs = [{"id": "ev-0001", "estado": "vigente", "escopo": ["19"], "tipo_evento": "sorteio_tema", "etapa_ref": "didatica",
                "descricao_literal": "Sorteio do ponto da Prova Didática", "data": jan("2026-10-31", "2026-10-31", "07:10", "08:10")},
               {"id": "ev-0002", "estado": "vigente", "escopo": ["19"], "tipo_evento": "entrega_documento", "etapa_ref": "didatica",
                "descricao_literal": "Entrega, por cada candidato, no horário do sorteio do seu ponto, do plano de aula",
                "data": jan("2026-10-31", "2026-10-31", "07:10", "08:10")},
               {"id": "ev-0003", "estado": "vigente", "escopo": ["17"], "tipo_evento": "prova", "etapa_ref": "escrita",
                "descricao_literal": "Prova escrita", "data": fx("2026-10-31")}]
        vagas = [{"codigo": {"numero": "19"}, "area_conhecimento": "Cirurgia Torácica"},
                 {"codigo": {"numero": "17"}, "area_conhecimento": "Sociologia das desigualdades sociais"}]
        with tempfile.TemporaryDirectory() as v:
            os.makedirs(os.path.join(v, "extracoes", "t")); os.makedirs(os.path.join(v, "_vigia"))
            json.dump({"sigla": "TESTE", "eventos": evs, "vagas": vagas}, open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w"))
            json.dump({"docs": {"u": {"status": "enviado", "tipo_provavel": "retificacao", "texto": "Sociologia das Desigualdades Sociais",
                                      "caminho": "documentos/t/r.pdf", "primeira_vez": "2026-10-26 07:00:00", "concursos": {"t": {}}}}},
                      open(os.path.join(v, "_vigia", "registro.json"), "w"))
            _, _, avisos, _, _, _ = A.executar(v, dt.date(2026, 10, 24), {"gerado_em": "2026-10-23", "concursos": {}})
        textos = [x["texto"] for x in avisos.get(("t", "19"), [])]
        self.assertTrue(any("Sorteio do ponto" in x for x in textos), textos)
        self.assertTrue(any("Entrega, por cada candidato" in x for x in textos), textos)
        self.assertFalse(avisos.get(("t", "17")))

    def test_compromisso_de_hoje_cedo_nao_entra(self):  # UFBA 06, área 12, rodada das 13h12
        evs = [{"tipo_evento": "sorteio_ordem", "descricao_literal": "Sorteio da ordem, presença obrigatória", "data": fx("2026-10-28", "08:00")},
               {"tipo_evento": "sorteio_ordem", "descricao_literal": "Sorteio da ordem do memorial, presença obrigatória", "data": fx("2026-10-29", "08:00")}]
        m = rodar_msgs(evs, dt.date(2026, 10, 28), dt.date(2026, 10, 27))[None]
        self.assertIn("29/10/2026", m)
        self.assertNotIn("28/10/2026 (quarta), às 08:00", m)


class Conferencia2910(unittest.TestCase):  # aviso de documento novo por área (conferência de 29/10/2026)
    def ev(self, i, escopo, tipo="sorteio_tema"):
        return {"id": i, "tipo_evento": tipo, "escopo": escopo, "estado": "vigente", "descricao_literal": i}

    def test_cada_area_recebe_o_evento_do_proprio_escopo(self):  # URCA 02
        quais = [self.ev("a01", ["01"]), self.ev("a02", ["02"]), self.ev("a03", ["03"])]
        out = A.itens_doc_por_area(quais, [None])
        self.assertEqual([(d, q["id"]) for d, q in out], [("01", "a01"), ("02", "a02"), ("03", "a03")])

    def test_destino_geral_nao_recebe_evento_de_area(self):  # URCA 02, "demais áreas"
        out = A.itens_doc_por_area([self.ev("a01", ["01"])], [None])
        self.assertNotIn(None, [d for d, _ in out])

    def test_documento_de_area_nao_vai_as_outras_areas(self):  # UNILA 204, Edital 303
        out = A.itens_doc_por_area([self.ev("pcd", ["02"], "procedimento_cotas")], ["01", "02", "03"])
        self.assertEqual([d for d, _ in out], ["02"])

    def test_evento_geral_vale_para_todos(self):
        out = A.itens_doc_por_area([self.ev("g", "geral", "resultado")], [None])
        self.assertEqual([(d, q["id"]) for d, q in out], [(None, "g")])

    def test_area_cancelada_fica_de_fora(self):
        out = A.itens_doc_por_area([self.ev("a01", ["01"]), self.ev("a02", ["02"])], [None], {"02"})
        self.assertEqual([d for d, _ in out], ["01"])

    def test_sem_evento_vai_a_todos_sem_rotulo(self):
        self.assertEqual(A.itens_doc_por_area([], [None, "05"]), [(None, None), ("05", None)])

    def test_resultado_de_banca_de_cotas_e_so_cota(self):  # UNILA 204
        self.assertTrue(A.so_cota(self.ev("pcd", ["02"], "procedimento_cotas")))


def rodar_publicos(eventos, hoje, anterior_dia, vagas=(), triagem=None):
    """Como rodar_msgs, mas devolve {área ou None: (mensagem de quem não marcou cota, mensagem de quem marcou)}."""
    with tempfile.TemporaryDirectory() as v:
        os.makedirs(os.path.join(v, "extracoes", "t"))
        evs = [dict({"estado": "vigente", "escopo": "geral", "id": f"ev-{k:04d}"}, **e) for k, e in enumerate(eventos, 1)]
        vgs = [{"codigo": {"literal": f"Área {c}", "numero": c}, "area_conhecimento": f"Área {c}"} for c in vagas]
        json.dump({"sigla": "TESTE", "numero_edital": "1/2026", "eventos": evs, "vagas": vgs},
                  open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w"))
        anterior = {"gerado_em": anterior_dia.isoformat(), "concursos": {}}
        if triagem is not None:
            json.dump(triagem, open(os.path.join(v, "extracoes", "t", "triagem-t.json"), "w"))
            anterior["concursos"]["t"] = {"docs": {}, "eventos": {}}
        concursos, _, avisos, _, _, _ = A.executar(v, hoje, anterior)
    c, gerais = concursos["t"], avisos.get(("t", None), [])
    out = {}
    for (_, area), its in avisos.items():
        its = its if area is None else gerais + its
        out[area] = tuple(A.mensagem(c, area, its, hoje, cota=k) if A.itens_do_publico(its, k) else None for k in (False, True))
    return out


class Conferencia3010(unittest.TestCase):
    """Conferência da fila de 30/10/2026: compromisso de cota de sábado fora da mensagem de sexta (IFSULDEMINAS 188)
    e aviso de documento novo sem os compromissos críticos do mesmo escopo (UFRGS 09, Polímeros)."""
    SEXTA, QUINTA = dt.date(2026, 10, 30), dt.date(2026, 10, 29)
    # IFSULDEMINAS 188: ev-0157 (deficiência), ev-0159 (heteroidentificação, 31/10) e ev-0160 (heteroidentificação, 01/11)
    PCD = {"tipo_evento": "procedimento_cotas", "fase": "convocacao", "escopo": ["MCH-5", "MCH-6"],
           "descricao_literal": "Avaliação presencial para caracterização da deficiência (Anexo II), no horário individual de cada "
                                "pessoa candidata (de 08:30 a 16:30); o não comparecimento exclui da concorrência às vagas reservadas",
           "data": jan("2026-10-31", "2026-10-31", "08:30", "16:30")}
    HID = {"tipo_evento": "procedimento_cotas", "fase": "convocacao", "escopo": ["MCH-5"],
           "descricao_literal": "Procedimento de Confirmação Complementar à Autodeclaração de pessoas pretas ou pardas, no horário "
                                "individual de cada candidato pelo Anexo I (de 10:00 a 13:00); quem não comparecer no horário estabelecido é excluído",
           "data": jan("2026-10-31", "2026-10-31", "10:00", "13:00")}
    HID2 = dict(HID, escopo=["MCH-5", "MCH-6"], data=jan("2026-11-01", "2026-11-01", "13:00", "15:30"),
                descricao_literal=HID["descricao_literal"].replace("10:00 a 13:00", "13:00 a 15:30"))

    def test_cota_com_comparecimento_num_dia_e_critico(self):
        self.assertTrue(A.critico(dict(self.PCD, estado="vigente")))
        envio = dict(self.PCD, descricao_literal="Envio da documentação comprobatória do pertencimento étnico; o não envio exclui",
                     data=jan("2026-10-14", "2026-10-31"))
        self.assertFalse(A.critico(envio))  # prazo de vários dias não é compromisso do dia

    def test_compromisso_de_sabado_avisa_na_sexta(self):
        m = rodar_publicos([self.PCD], self.SEXTA, self.QUINTA, vagas=["MCH-5", "MCH-6"])
        for area in ("MCH-5", "MCH-6"):
            sem, com = m[area]
            self.assertIsNone(sem)  # só quem marcou cota
            self.assertIn("31/10/2026 (sábado), das 08:30 às 16:30: Avaliação presencial para caracterização da deficiência", com)
            self.assertIn("(é amanhã)", com)

    def test_resultado_de_sabado_continua_sem_aviso_na_sexta(self):  # decisão de 22/10: resultado tem um aviso só
        m = rodar_publicos([{"tipo_evento": "resultado_final", "descricao_literal": "Resultado final do concurso",
                           "data": fx("2026-10-31", "15:00")}], self.SEXTA, self.QUINTA)
        self.assertEqual(m, {})

    def test_mensagem_de_cota_leva_o_sabado_e_o_domingo(self):  # MCH-5 e MCH-6, quem marcou cota
        m = rodar_publicos([self.PCD, self.HID, self.HID2], self.SEXTA, self.QUINTA, vagas=["MCH-5", "MCH-6"])
        com = m["MCH-5"][1]
        self.assertIn("31/10/2026 (sábado), das 08:30 às 16:30: Avaliação presencial", com)
        self.assertIn("31/10/2026 (sábado), das 10:00 às 13:00: Procedimento de Confirmação Complementar", com)
        self.assertIn("01/11/2026 (domingo), das 13:00 às 15:30: Procedimento de Confirmação Complementar", com)
        self.assertIn("31/10/2026 (sábado), das 08:30 às 16:30: Avaliação presencial", m["MCH-6"][1])
        self.assertNotIn("das 10:00 às 13:00", m["MCH-6"][1])  # a heteroidentificação de 31/10 é só da MCH-5

    def test_complemento_leva_o_compromisso_de_cota_do_meio(self):  # em dia com rodada, pelo complemento
        seg, dom = dt.date(2026, 10, 26), dt.date(2026, 10, 25)
        pcd = dict(self.PCD, data=jan("2026-10-27", "2026-10-27", "08:30", "16:30"))
        prova = {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["MCH-5"], "descricao_literal": "Prova de Desempenho Didático",
                 "data": fx("2026-10-28", "14:00")}
        sem, com = rodar_publicos([pcd, prova], seg, dom, vagas=["MCH-5", "MCH-6"])["MCH-5"]
        self.assertIn("27/10/2026 (terça), das 08:30 às 16:30: Avaliação presencial", com)
        self.assertNotIn("Avaliação presencial", sem)

    # UFRGS 09, área 09 (Polímeros): a retificação de 29/10 só trocou o prédio da prova escrita de 09/11, 09:30
    TRI = [{"sha256": "a", "caminho": "ci.pdf", "tipo": "cronograma", "data_publicacao": {"valor": "2026-10-13"}},
           {"sha256": "b", "caminho": "ret.pdf", "tipo": "retificacao_cronograma", "data_publicacao": {"valor": "2026-10-29"},
            "escopo": {"valor": ["09"]}}]
    INST = {"tipo_evento": "outro", "escopo": ["09"], "fonte": {"documento": "ci.pdf"},
            "descricao_literal": "Ato de Instalação do Concurso (art. 21), sessão obrigatória para todos os candidatos; não será "
                                 "permitida a participação no Concurso de Candidato que não esteja presente no início",
            "data": fx("2026-11-09", "08:30")}
    ESC = {"tipo_evento": "prova", "etapa_ref": "escrita", "escopo": ["09"], "fonte": {"documento": "ret.pdf"},
           "descricao_literal": "Sessão da Prova Escrita (arts. 22 e 23), sessão obrigatória para todos os candidatos; duração máxima de 4 horas",
           "data": fx("2026-11-09", "09:30")}
    ENV = {"tipo_evento": "entrega_documento", "etapa_ref": "didatica", "escopo": ["09"], "fonte": {"documento": "ci.pdf"},
           "descricao_literal": "Envio do Título e Resumo da Prova Didática e do Projeto de Pesquisa ou Extensão",
           "data": fx("2026-11-05", "23:59")}

    def test_documento_novo_leva_os_criticos_do_mesmo_dia_e_da_janela(self):
        m = rodar_publicos([self.INST, self.ESC, self.ENV], self.SEXTA, self.QUINTA, vagas=["09", "13"], triagem=self.TRI)
        sem = m["09"][0]
        self.assertIn("Sessão da Prova Escrita (arts. 22 e 23), sessão obrigatória para todos os candidatos; duração máxima de 4 horas: 09/11/2026", sem)
        self.assertIn("09/11/2026 (segunda), às 08:30: Ato de Instalação do Concurso", sem)
        self.assertIn("05/11/2026 (quinta), às 23:59: Envio do Título e Resumo", sem)
        self.assertNotIn("13", m)  # a outra área não recebe nada

    def test_documento_novo_de_data_distante_so_leva_o_mesmo_dia(self):
        inst = dict(self.INST, data=fx("2027-01-11", "08:30"))
        esc = dict(self.ESC, data=fx("2027-01-11", "09:30"))
        env = dict(self.ENV, data=fx("2026-11-05", "23:59"))  # no caminho, mas fora da antecedência da prova (30 dias)
        sem = rodar_publicos([inst, esc, env], self.SEXTA, self.QUINTA, vagas=["09"], triagem=self.TRI)["09"][0]
        self.assertIn("11/01/2027 (segunda), às 08:30: Ato de Instalação do Concurso", sem)
        self.assertNotIn("Envio do Título", sem)

    def test_ancora_so_de_cota_nao_completa_a_mensagem_de_todos(self):
        prova = {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["MCH-5"], "descricao_literal": "Prova de Desempenho Didático",
                 "data": fx("2026-11-03", "14:00")}
        hid = dict(self.HID, data=jan("2026-11-04", "2026-11-04", "13:00", "15:30"))  # aviso de 2 dias sai em 02/11
        sem, com = rodar_publicos([prova, hid], dt.date(2026, 11, 2), dt.date(2026, 11, 1), vagas=["MCH-5"])["MCH-5"]
        self.assertIsNone(sem)  # sem cota, a mensagem de 02/11 não teria nada além do complemento
        self.assertIn("03/11/2026 (terça), às 14:00: Prova de Desempenho Didático", com)


class SuspensaoPorArea(unittest.TestCase):  # UFBA 06, Área 18, decisão de 28/10/2026
    def ev(self, tipo, escopo, data):
        return {"tipo_evento": tipo, "estado": "vigente", "escopo": escopo, "data": {"forma": "fixa", "data": data}}

    def test_suspensao_de_area_nao_suspende_o_concurso(self):
        c = {"eventos": [self.ev("suspensao", ["18"], "2026-10-26")]}
        self.assertEqual(A.situacao(c), ("ativo", {"18"}))

    def test_retomada_da_area_devolve_a_area(self):
        c = {"eventos": [self.ev("suspensao", ["18"], "2026-10-26"), self.ev("retomada", ["18"], "2026-11-10")]}
        self.assertEqual(A.situacao(c), ("ativo", set()))

    def test_suspensao_geral_continua_suspendendo(self):
        c = {"eventos": [self.ev("suspensao", "geral", "2026-10-26"), self.ev("cancelamento", ["05"], "2026-10-20")]}
        self.assertEqual(A.situacao(c), ("suspenso", {"05"}))


class Conferencia0111(unittest.TestCase):
    """Conferência da fila de 01/11/2026: prova escrita geral fora da mensagem das demais áreas (UFERSA 030), compromissos
    dos dias seguintes (UERJ, UFU 118), leitura da prova sem data (UERJ) e textos (IFMT 03, IFSULDEMINAS 188, UFPel 028,
    UFERSA 030, UNILA 240)."""
    DOM, SAB = dt.date(2026, 11, 1), dt.date(2026, 10, 31)

    def test_evento_geral_do_complemento_vai_as_demais_areas(self):  # UFERSA 030, Grupos I e III
        banca = {"tipo_evento": "portaria_banca", "descricao_literal": "Divulgação das bancas Examinadoras", "data": fx("2026-11-03")}
        escrita = {"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova Escrita dissertativa",
                   "data": fx("2026-11-22", "08:30")}
        did1 = {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["01"], "descricao_literal": "Prova didática, Grupo I",
                "data": fx("2026-12-01", "08:00")}
        did3 = dict(did1, escopo=["03"], descricao_literal="Prova didática, Grupo III", data=fx("2026-12-03", "08:00"))
        m = rodar_msgs([banca, escrita, did1, did3], self.DOM, self.SAB, vagas=["01", "03"])
        self.assertIn("22/11/2026 (domingo), às 08:30: Prova Escrita dissertativa", m[None])  # Grupo III, demais áreas
        self.assertEqual(sum(l.count("Prova Escrita dissertativa") for l in linhas(m["01"])), 1)  # Grupo I, uma vez só
        self.assertIn("Prova didática, Grupo I", m["01"])
        self.assertNotIn("03", m)  # a área 03 não ganha mensagem própria

    def test_compromisso_proximo_leva_os_dias_seguintes(self):  # UERJ Seleção 2026/229
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita - 03/11/2026, das 9h às 13h",
                "data": jan("2026-11-03", "2026-11-03", "09:00", "13:00")},
               {"tipo_evento": "outro", "etapa_ref": "didatica", "descricao_literal": "Divulgação da lista de pontos para a prova de aula",
                "data": {"forma": "condicionada", "condicao_literal": "imediatamente após o resultado da Prova Escrita"}},
               {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "descricao_literal": "Sorteio do ponto para a prova de aula - 04/11/2026, às 9h",
                "data": fx("2026-11-04", "09:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova de aula - 05/11/2026, às 9h",
                "data": fx("2026-11-05", "09:00")},
               {"tipo_evento": "prova", "etapa_ref": "pratica", "descricao_literal": "Prova prática", "data": fx("2026-11-09", "09:00")}]
        msg = rodar_msgs(evs, self.DOM, self.SAB)[None]
        self.assertIn("04/11/2026 (quarta), às 09:00: Sorteio do ponto para a prova de aula", msg)
        self.assertIn("05/11/2026 (quinta), às 09:00: Prova de aula", msg)
        self.assertNotIn("Prova prática", msg)  # depois dos três dias seguintes

    def test_aviso_de_30_dias_nao_arrasta_os_dias_seguintes(self):
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita", "data": fx("2026-12-01", "10:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova de aula", "data": fx("2026-12-03", "09:00")}]
        msg = rodar_msgs(evs, self.DOM, self.SAB)[None]
        self.assertIn("Prova escrita", msg)
        self.assertNotIn("Prova de aula", msg)

    def test_comparecimento_leva_o_evento_a_que_se_refere(self):  # UERJ 244, leitura da prova escrita
        comp = {"tipo_evento": "outro", "etapa_ref": "escrita", "data": fx("2026-11-24", "08:30"),
                "descricao_literal": "Comparecimento obrigatório às 08:30 de 24/11/2026, 30 [trinta] minutos antes da leitura da prova escrita"}
        leitura = {"tipo_evento": "outro", "etapa_ref": "escrita", "descricao_literal": "Leitura da prova escrita - das 9 às 19h",
                   "data": jan("2026-11-24", "2026-11-24", "09:00", "19:00")}
        outra = {"tipo_evento": "outro", "etapa_ref": "didatica", "descricao_literal": "Reunião da banca", "data": fx("2026-11-24", "09:15")}
        msg = rodar_msgs([comp, leitura, outra], dt.date(2026, 11, 17), dt.date(2026, 11, 16))[None]
        self.assertIn("24/11/2026 (terça), das 09:00 às 19:00: Leitura da prova escrita", msg)
        self.assertNotIn("Reunião da banca", msg)  # outra etapa

    def test_preliminar_nao_e_eliminacao(self):  # defeito anotado em 22/10/2026
        self.assertFalse(A.critico({"tipo_evento": "resultado", "estado": "vigente", "data": fx("2026-11-10"),
                                    "descricao_literal": "Divulgação preliminar da pontuação obtida na Prova de Desempenho Didático"}))
        self.assertFalse(A.critico({"tipo_evento": "outro", "estado": "vigente", "data": fx("2026-11-09"),
                                    "descricao_literal": "Publicação do Gabarito Preliminar da Prova Objetiva"}))
        self.assertTrue(A.critico({"tipo_evento": "resultado", "estado": "vigente", "data": fx("2026-11-10"),
                                   "descricao_literal": "Sessão de resultado; a ausência elimina o candidato"}))

    def test_nenhuma_expressao_de_presenca_casa_preliminar(self):  # seção 19/24: confere ELIMINA e PRESENCA juntas
        for t in ("Resultado Preliminar", "PRELIMINAR", "preliminarmente", "Divulgação preliminar da classificação"):
            self.assertFalse(A.ELIMINA.search(t), t)
            self.assertFalse(A.PRESENCA.search(t), t)
        for t in ("a ausência elimina o candidato", "será eliminado", "Eliminação do candidato ausente"):
            self.assertTrue(A.ELIMINA.search(t), t)
        self.assertFalse(A.ELIMINA.search("etapa eliminatória"))

    def test_presenca_facultativa_nao_e_compromisso(self):  # UFBA 06, área 22
        self.assertFalse(A.critico({"tipo_evento": "resultado", "estado": "vigente", "data": fx("2026-11-04", "17:00"),
                                    "descricao_literal": "Sessão pública da Congregação para divulgação dos resultados (presença facultativa)"}))

    def test_campus_de_lotacao_sai_do_rotulo(self):  # IFMT 03
        lit = "Prova de Desempenho Didático, Física (IFMT Campus Confresa), conforme o cronograma"
        self.assertEqual(A.rotulo({"tipo_evento": "prova", "descricao_literal": lit, "_lotacao": ["Confresa"]}),
                         "Prova de Desempenho Didático, Física, conforme o cronograma")
        lit15 = "Prova de Desempenho Didático, Português (IFMT Campus Confresa CR de Canarana), conforme o cronograma"
        self.assertNotIn("Campus", A.rotulo({"tipo_evento": "prova", "descricao_literal": lit15,
                                             "_lotacao": ["Confresa - Centro de Referência de Canarana"]}))
        # campus que não é o da lotação é o local da prova e fica
        self.assertIn("(IFMT Campus Cuiabá Bela Vista)", A.rotulo({"tipo_evento": "prova", "descricao_literal": lit.replace("Confresa", "Cuiabá Bela Vista"),
                                                                    "_lotacao": ["Confresa"]}))

    def test_lotacao_vem_do_quadro_de_vagas(self):
        evs = [{"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["06"], "data": fx("2026-11-03", "08:00"),
                "descricao_literal": "Prova de Desempenho Didático, Física (IFMT Campus Confresa)"}]
        vagas = [{"codigo": {"numero": "06"}, "unidade": "Confresa", "area_conhecimento": "Física"}]
        m = rodar_msgs(evs, self.DOM, self.SAB, extra={"vagas": vagas})
        self.assertIn("Prova de Desempenho Didático, Física (faltam 2 dias)", m["06"])

    def test_conflito_nao_e_cortado_no_meio(self):  # UFPel 028, área 13
        lit = ("Início do Concurso, com Instalação da Banca Examinadora, área 13, em 30/11/2026: a seção 2 do formulário dá o horário "
               "de início do Concurso às 08 horas e o cronograma dá a Instalação da Banca às 08:30 horas. É obrigatório o comparecimento "
               "pontual; a ausência ou atraso implicará na eliminação do(a) candidato(a) no concurso (item 6.5 do edital)")
        r = A.rotulo({"tipo_evento": "outro", "descricao_literal": lit})
        self.assertIn("Instalação da Banca às 08:30 horas", r)
        # conferência de 13/12/2026: a eliminação cortada volta como marca no fim
        self.assertTrue(r.endswith("... (sob pena de eliminação)"))
        self.assertEqual(A.corta("a " * 50 + "b" * 200), ("a " * 50 + "b" * 200)[:180].rsplit(" ", 1)[0] + "...")  # frase sem fim perto

    def test_cartao_do_portal_vira_titulo(self):  # UFERSA 030
        t = "📁 Anexo II - Cronograma Provisório de Atividades OUTRO Cronograma provisório das atividades do concurso. 20/09/2026 Abrir"
        self.assertEqual(A.limpa_titulo(t), "Anexo II - Cronograma Provisório de Atividades")
        self.assertEqual(A.limpa_titulo("📄 Edital 033/2026 - Retificação do Edital 030/2026 EDITAL Edital de Retificação do Edital 030/2026 13/10/2026 Abrir"),
                         "Edital 033/2026 - Retificação do Edital 030/2026")
        cam = "documentos/u/anexo-ii-cronograma-provisorio-retificado-27-10-2026.pdf"
        self.assertEqual(A.titulo_doc(cam, {}, {cam: {"texto": t}}), "Anexo II - Cronograma Provisório de Atividades (retificado)")

    def test_fonte_superada_avisa_a_versao_posterior(self):  # IFMT 03
        a, b = "documentos/i/cronograma-da-prova-de-desempenho-didatico.pdf", "documentos/i/cronograma-da-prova-de-desempenho-didatico-apos-recursos.pdf"
        tri = {a: {"data_publicacao": {"valor": "2026-10-09"}}, b: {"data_publicacao": {"valor": "2026-10-14"}},
               "documentos/i/cronograma-da-prova-de-desempenho-didatico-resultado.pdf": {"data_publicacao": {"valor": "2026-10-20"}}}
        self.assertEqual(A.superados(tri), {a: b})
        c = {"sigla": "IFMT", "_slug": "i", "_triagem": [], "_areas": {}, "eventos": [], "_titulos": {a: "Cronograma 09/10", b: "Cronograma após recursos"},
             "_superado_por": {a: b}}
        msg = A.mensagem(c, None, [{"tipo": "agendado", "data": self.DOM, "texto": "x", "fonte": {"documento": a, "item": "2"}}], self.DOM)
        self.assertIn("Fonte: Cronograma 09/10 (há versão posterior: Cronograma após recursos), item 2.", msg)

    def test_sorteio_de_prova_que_ja_passou_nao_vira_aviso(self):  # IFSULDEMINAS 188
        tri = {"numero_literal": {"valor": "Sorteio dos Temas para a Prova Didático Pedagógica, Provas do dia 31/10/2026"}}
        self.assertTrue(A.sorteio_passado([], "s.pdf", tri, "Sorteio Temas 31 10", self.DOM))
        self.assertFalse(A.sorteio_passado([], "s.pdf", tri, "Sorteio Temas 31 10", self.SAB))
        self.assertFalse(A.sorteio_passado([], "s.pdf", {"numero_literal": {"valor": "Sorteio dos temas"}}, "Sorteio", self.DOM))

    def test_linha_que_repete_o_comeco_de_outra_sai(self):  # UNILA 240, mesmo arquivo em dois links
        c = {"sigla": "UNILA", "_slug": "u", "_triagem": [{"caminho": "a", "sha256": "x"}, {"caminho": "b", "sha256": "x"}],
             "_areas": {}, "eventos": [], "_titulos": {"a": "Edital 309/2026", "b": "Edital 309/2026"}}
        its = [{"tipo": "documento", "doc": "a", "texto": "saiu a lista preliminar de inscrições homologadas: Relação provisória", "fonte": {"documento": "a"}},
               {"tipo": "documento", "doc": "b", "texto": "saiu a lista preliminar de inscrições homologadas", "fonte": {"documento": "b"}}]
        self.assertEqual(linhas(A.mensagem(c, None, its, self.DOM)), ["• Saiu a lista preliminar de inscrições homologadas: Relação provisória"])


class Conferencia0211(unittest.TestCase):
    """Conferência da fila de 02/11/2026: evento crítico sem data cuja referência é uma prova ou um resultado da mensagem
    (UFV 47 e 48, UFBA 06, UERJ 2026/243), leitura da prova escrita (UERJ) e "último dia" de entrega imediata (UERJ 232)."""
    SEG, DOM = dt.date(2026, 11, 2), dt.date(2026, 11, 1)

    def test_entrega_relativa_a_didatica_vai_com_a_didatica(self):  # UFV 47
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova de Conhecimento", "data": fx("2026-11-09", "09:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova de Didática", "data": fx("2026-11-11")},
               {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "descricao_literal": "Sorteio de 1 ponto",
                "data": {"forma": "condicionada", "condicao_literal": "em sessão pública, após a revelação dos aprovados na Prova de Conhecimento"}},
               {"tipo_evento": "entrega_documento", "etapa_ref": "projeto", "descricao_literal": "Entrega do texto do Projeto",
                "data": {"forma": "relativa", "quantidade": 3, "unidade": "horas", "sentido": "apos",
                         "evento_ancora": "início da aula do primeiro candidato sorteado para a Prova de Didática (prova, didatica)"}}]
        msg = rodar_msgs(evs, self.SEG, self.DOM)[None]
        self.assertIn("Sorteio de 1 ponto (a referência é Prova de Didática, em 11/11/2026 (quarta))", msg)
        self.assertIn("Entrega do texto do Projeto (a referência é Prova de Didática", msg)
        ls = linhas(msg)
        self.assertLess(ls.index(next(l for l in ls if "Sorteio de 1 ponto" in l)), ls.index(next(l for l in ls if "Projeto" in l)))

    def test_segunda_prova_pelo_ordinal(self):  # UFBA 06, área 10
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita", "data": fx("2026-11-03", "09:30")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova didática", "data": fx("2026-11-04", "11:00")},
               {"tipo_evento": "entrega_documento", "etapa_ref": "memorial", "descricao_literal": "apresentar o Memorial",
                "data": {"forma": "condicionada", "condicao_literal": "antes do início da segunda Prova do concurso"}}]
        msg = rodar_msgs(evs, self.SEG, self.DOM)[None]
        self.assertIn("Apresentar o Memorial (a referência é Prova didática, em 04/11/2026 (quarta), às 11:00)", msg)

    def test_segunda_prova_pelo_sorteio_quando_falta_a_prova(self):  # UFBA 06, área 13
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita", "data": fx("2026-11-04", "09:30")},
               {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "descricao_literal": "Sorteio dos pontos da Prova Didática", "data": fx("2026-11-05", "08:00")},
               {"tipo_evento": "entrega_documento", "etapa_ref": "memorial", "descricao_literal": "apresentar o Memorial",
                "data": {"forma": "condicionada", "condicao_literal": "antes do início da segunda Prova do concurso"}}]
        msg = rodar_msgs(evs, self.SEG, self.DOM)[None]
        self.assertIn("Apresentar o Memorial (a referência é Sorteio dos pontos da Prova Didática", msg)

    def test_entrega_apos_o_resultado(self):  # UERJ 2026/243
        evs = [{"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova de aula", "data": fx("2026-11-04", "09:00")},
               {"tipo_evento": "resultado", "etapa_ref": "didatica", "descricao_literal": "Resultado da prova de aula", "data": fx("2026-11-04", "17:00")},
               {"tipo_evento": "entrega_documento", "etapa_ref": "titulos", "descricao_literal": "Entrega de Títulos e Trabalhos",
                "data": {"forma": "condicionada", "condicao_literal": "imediatamente após o resultado da Prova de Aula"}}]
        msg = rodar_msgs(evs, self.SEG, self.DOM)[None]
        self.assertIn("Entrega de Títulos e Trabalhos (a referência é Resultado da prova de aula, em 04/11/2026 (quarta), às 17:00)", msg)
        ls = linhas(msg)
        self.assertEqual(ls[-1].split(":")[0], "• imediatamente após o resultado da Prova de Aula")

    def test_referencia_a_instalacao_nao_vai_com_a_prova(self):  # UFMG 1632
        evs = [{"tipo_evento": "prova", "etapa_ref": "pratica", "descricao_literal": "Prova Prática", "data": fx("2026-11-04", "13:30")},
               {"tipo_evento": "sorteio_ordem", "etapa_ref": "pratica", "descricao_literal": "Sorteio da ordem",
                "data": {"forma": "condicionada", "condicao_literal": "na sessão de instalação; no agrupamento, no início da primeira prova"}}]
        self.assertNotIn("a referência é", rodar_msgs(evs, self.SEG, self.DOM)[None])  # o "antes de" do aviso da própria prova continua

    def test_referencia_a_outro_tipo_nao_vai(self):  # UFTM 28: "1 hora antes do confinamento"
        evs = [{"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova didática", "data": fx("2026-11-04", "08:00")},
               {"tipo_evento": "entrega_documento", "etapa_ref": "didatica", "descricao_literal": "Entrega do plano",
                "data": {"forma": "relativa", "quantidade": 1, "unidade": "horas", "sentido": "antes", "evento_ancora": "confinamento (confinamento, didatica)"}}]
        self.assertNotIn("Entrega do plano", rodar_msgs(evs, self.SEG, self.DOM)[None])

    def test_leitura_da_prova_escrita_e_compromisso(self):  # UERJ 2026/243
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita", "data": jan("2026-11-04", "2026-11-04", "09:00", "13:00")},
               {"tipo_evento": "outro", "etapa_ref": "escrita", "descricao_literal": "Leitura da prova escrita - 04/11/2026, às 13 h.", "data": fx("2026-11-04", "13:00")}]
        self.assertIn("04/11/2026 (quarta), às 13:00: Leitura da prova escrita", rodar_msgs(evs, self.SEG, self.DOM)[None])

    def test_entrega_imediata_nao_e_ultimo_dia(self):  # UERJ 2026/232
        evs = [{"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova de aula", "data": fx("2026-11-04", "09:00")},
               {"tipo_evento": "entrega_documento", "etapa_ref": "titulos", "data": fx("2026-11-05"),
                "descricao_literal": "Entrega de Títulos e Trabalhos - 06/11/2026, imediatamente após o resultado da Prova de Aula."}]
        msg = rodar_msgs(evs, self.SEG, self.DOM)[None]
        self.assertIn("Entrega de Títulos e Trabalhos", msg)
        self.assertNotIn("último dia", msg)


class ResolvidaEmComoTexto(unittest.TestCase):
    # rodada de 10/11/2026: resolvida_em gravado como texto derrubava a rodada (AttributeError)
    def test_formas(self):
        self.assertEqual(A.caminho_resolucao({"resolvida_em": {"caminho": "documentos/x/a.pdf", "data": "2026-11-09"}}), "documentos/x/a.pdf")
        self.assertEqual(A.caminho_resolucao({"resolvida_em": "documentos/x/a.pdf"}), "documentos/x/a.pdf")
        self.assertIsNone(A.caminho_resolucao({"resolvida_em": "2026-11-09"}))
        self.assertIsNone(A.caminho_resolucao({"resolvida_em": None}))
        self.assertIsNone(A.caminho_resolucao({}))


class Conferencia2312(unittest.TestCase):
    """Conferência dos avisos de 23/12/2026."""
    HOJE, ONTEM = dt.date(2026, 12, 23), dt.date(2026, 12, 22)

    def homologados(self, com_recurso):  # UFRGS 11
        doc = "documentos/t/HI-53.pdf"
        evs = [{"tipo_evento": "homologacao_inscricoes", "fase": "final", "descricao_literal": "Edital HI nº 53, resultado das inscrições",
                "data": fx("2026-12-22"), "fonte": {"documento": doc}}]
        if com_recurso:
            evs.append({"tipo_evento": "recurso", "descricao_literal": "Recurso contra o resultado das inscrições", "fonte": {"documento": doc},
                        "data": {"forma": "relativa", "quantidade": 5, "unidade": "dias_uteis", "sentido": "apos",
                                 "evento_ancora": "divulgação do Edital HI (homologacao_inscricoes)"}})
        tri = [{"caminho": doc, "sha256": "a", "tipo": "homologados_final", "pertence": {"valor": "sim"}, "leitura": "le",
                "data_publicacao": {"valor": "2026-12-22"}, "escopo": {"valor": "geral"}}]
        return rodar_publicos(evs, self.HOJE, self.ONTEM, triagem=tri)[None][0]

    def test_lista_com_recurso_nao_e_final(self):
        m = self.homologados(True)
        self.assertIn("lista de inscrições homologadas, da qual ainda cabe recurso", m)
        self.assertNotIn("lista final", m)
        self.assertIn("lista final de inscrições homologadas", self.homologados(False))

    def test_link_do_diario_oficial_usa_o_numero_do_edital(self):  # UFMA 400
        t = A.titulo_doc("d/x.pdf", {"d/x.pdf": {"numero_literal": {"valor": "Edital nº 405"}, "tipo": "retificacao"}},
                         {"d/x.pdf": {"texto": "Link para o Diário Oficial da União"}})
        self.assertEqual(t, "Edital nº 405")

    def test_prorrogacao_sem_hora_diz_a_hora_do_prazo_original(self):  # UNESP 107
        velho = {"tipo_evento": "inscricao", "descricao_literal": "Inscrições", "estado": "substituido", "escopo": "geral",
                 "data": jan("2026-10-27", "2026-11-26", "09:00", "17:00")}
        novo = dict(velho, estado="vigente", descricao_literal="Inscrições; período prorrogado até 26/12/2026",
                    data={"forma": "janela", "inicio": {"data": "2026-10-27", "hora": "09:00"}, "fim": {"data": "2026-12-26"}})
        d = dt.date(2026, 12, 26)
        A.marcar_hora_original([velho, novo])
        self.assertIn("o prazo original fechava às 17:00", A.item_agendado(novo, "fim", d, self.HOJE, {})["texto"])
        outro = dict(novo, descricao_literal="Inscrições")
        outro.pop("_hora_original")
        A.marcar_hora_original([velho, outro])
        self.assertNotIn("prazo original", A.item_agendado(outro, "fim", d, self.HOJE, {})["texto"])


class Conferencia2212(unittest.TestCase):
    """Conferência dos avisos de 22/12/2026, UFERSA 030."""
    LIT = ("Resultado preliminar - Análise documental para caracterização da deficiência",
           "Resultado preliminar - Procedimento de Confirmação Complementar")

    def titulo(self, texto, lit):
        return A.titulo_doc("d/x.pdf", {"d/x.pdf": {"numero_literal": {"valor": lit}, "tipo": "resultado_etapa"}}, {"d/x.pdf": {"texto": texto}})

    def test_link_que_so_diz_a_fase_usa_o_titulo_do_documento(self):
        for lit in self.LIT:
            t = self.titulo("Resultado preliminar (PDF)", lit)
            self.assertEqual(t, lit)
            self.assertTrue(A.titulo_so_cota(t))

    def test_link_que_diz_a_etapa_ou_literal_sem_resultado_fica(self):
        self.assertEqual(self.titulo("Resultado preliminar da prova escrita", self.LIT[0]), "Resultado preliminar da prova escrita")
        self.assertEqual(self.titulo("Resultado final", "Edital nº 136, de 18 de dezembro de 2026"), "Resultado final")

    def test_confirmacao_complementar_com_outra_etapa_vai_a_todos(self):
        self.assertFalse(A.titulo_so_cota("Resultado da prova didática e da confirmação complementar"))

    def test_prazo_sem_hora_no_ultimo_dia_avisa_que_pode_ter_terminado(self):
        evs = [Conferencia2112.DEF, Conferencia2112.REC]
        c, avisos = rodar_avisos(evs, dt.date(2026, 12, 22), dt.date(2026, 12, 21))
        m = A.mensagem(c["t"], None, avisos[("t", None)], dt.date(2026, 12, 22), cota=True)
        self.assertIn("pode já ter terminado", m)
        self.assertNotIn("a hora-limite é a mesma", m)


class Conferencia2112(unittest.TestCase):
    """Conferência dos avisos de 21/12/2026."""
    DEF = {"tipo_evento": "procedimento_cotas", "fase": "resultado", "modalidade": "pcd",
           "descricao_literal": "Resultado da avaliação presencial da deficiência", "data": fx("2026-12-21")}
    REC = {"tipo_evento": "recurso", "descricao_literal": "Recurso ao resultado da análise do fenótipo: 24 horas, após a publicação do resultado",
           "data": {"forma": "relativa", "quantidade": 24, "unidade": "horas", "sentido": "apos",
                    "evento_ancora": "publicação do resultado (procedimento_cotas, resultado)"}}

    def resolver(self, res=None, **data):
        return A.resolver_relativas([dict(res or self.DEF, id="ev-0001", estado="vigente", escopo="geral"),
                                     dict(self.REC, id="ev-0002", estado="vigente", escopo="geral", data=dict(self.REC["data"], **data))],
                                    {"01": "x", "02": "y"}, dt.date(2026, 12, 21))[0]

    def test_recurso_de_24_horas_sem_hora_na_ancora(self):  # UFERSA 030
        d = self.resolver()
        self.assertEqual([(x["data"]["data"], x["data"]["hora"], x["escopo"]) for x in d], [("2026-12-22", None, "geral")])
        self.assertTrue(A.so_cota(d[0]))
        c, avisos = rodar_avisos([self.DEF, self.REC], dt.date(2026, 12, 21), dt.date(2026, 12, 20))
        self.assertEqual(A.itens_do_publico(avisos[("t", None)], False), [])
        m = A.mensagem(c["t"], None, avisos[("t", None)], dt.date(2026, 12, 21), cota=True)
        self.assertIn("22/12/2026 (terça): último dia: Recurso ao resultado", m)
        self.assertIn("a hora-limite é a mesma em que saiu a publicação", m)

    def test_sem_hora_so_dias_inteiros_e_para_a_frente(self):
        self.assertEqual(self.resolver(quantidade=36), [])
        self.assertEqual(self.resolver(sentido="antes"), [])
        self.assertEqual(self.resolver(quantidade=48)[0]["data"]["data"], "2026-12-23")

    def test_com_hora_na_ancora_continua_igual(self):
        d = self.resolver(dict(self.DEF, data=fx("2026-12-21", "17:00")))
        self.assertEqual((d[0]["data"]["data"], d[0]["data"]["hora"], d[0].get("_sem_hora")), ("2026-12-22", "17:00", None))

    def test_prova_que_continua_traz_o_sorteio_da_vespera(self):  # UFCSPA 118, área 09
        def ev(tipo, dia, h1, h2, lit):
            return {"tipo_evento": tipo, "etapa_ref": "didatica", "escopo": ["09"], "descricao_literal": lit, "data": jan(dia, dia, h1, h2)}
        evs = [ev("sorteio_tema", "2027-01-19", "08:55", "17:55", "Sorteio do ponto, turma 1; o atraso elimina"),
               ev("prova", "2027-01-20", "08:55", "17:55", "Prova Didática, turma 1"),
               ev("sorteio_tema", "2027-01-21", "08:55", "14:55", "Sorteio do ponto, turma 2; o atraso elimina"),
               ev("prova", "2027-01-22", "08:55", "14:55", "Prova Didática, turma 2")]
        m = rodar_msgs(evs, dt.date(2026, 12, 21), dt.date(2026, 12, 20), vagas=["09"], triagem=[])["09"]
        for x in ("turma 1; o", "Didática, turma 1", "21/01/2027 (quinta), das 08:55 às 14:55: Sorteio do ponto, turma 2", "Didática, turma 2"):
            self.assertIn(x, m)


class TextosConfusosDe2512(unittest.TestCase):
    """Conferência de 25/12/2026: FMUSP 152 a 199 (de que ato o prazo é contado) e IFMG 1077 (data e hora dos sorteios)."""
    REC = {"tipo_evento": "recurso", "descricao_literal": "recurso contra a apreciação das inscrições, contado da publicação do ato",
           "data": {"forma": "relativa", "quantidade": 10, "unidade": "dias_corridos", "sentido": "apos",
                    "evento_ancora": "publicação da apreciação das inscrições (homologacao_inscricoes)"},
           "fonte": {"documento": "documentos/t/Edital DVACAD-FM-152-2026.pdf"}}

    def ato(self, dia, doc="Edital DVACAD-FM-271-2026.pdf"):
        return {"tipo_evento": "homologacao_inscricoes", "fase": "final", "descricao_literal": "Julgamento das inscrições",
                "data": fx(dia), "fonte": {"documento": "documentos/t/" + doc}}

    def recurso(self, dia_ato, hoje, **k):
        return rodar_msgs([self.REC, self.ato(dia_ato, **k)], hoje, hoje - dt.timedelta(days=1))[None]

    def test_prazo_calculado_diz_de_que_ato_e_onde_saiu(self):
        t = self.recurso("2026-12-16", dt.date(2026, 12, 25))
        self.assertIn("; conta do edital: 10 dias depois da homologação das inscrições, em 16/12/2026 (quarta) (Edital DVACAD-FM-271-2026); "
                      "como o último dia cai no sábado, confirme com a instituição como e até quando enviar (é amanhã)", t)

    def test_prazo_em_dia_de_semana_nao_manda_confirmar(self):
        t = self.recurso("2026-12-18", dt.date(2026, 12, 27))
        self.assertIn("em 18/12/2026 (sexta) (Edital DVACAD-FM-271-2026) (é amanhã)", t)
        self.assertNotIn("confirme com a instituição", t)

    def test_documento_sem_nome_util_ou_o_mesmo_do_prazo_nao_e_citado(self):
        for doc in ("4912608e-d785-442b-9ccd-cf5ab92cb30e.pdf", "edital.pdf", "Edital DVACAD-FM-152-2026.pdf"):
            self.assertIn("em 18/12/2026 (sexta) (é amanhã)", self.recurso("2026-12-18", dt.date(2026, 12, 27), doc=doc))

    PROVAS = [{"tipo_evento": "prova", "etapa_ref": et, "descricao_literal": "Realização das Provas Objetiva e Dissertativa",
               "data": fx("2027-01-24")} for et in ("objetiva", "escrita")]
    DID = {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Realização da Prova de Desempenho Didático",
           "data": {"forma": "janela", "inicio": {"data": "2027-04-19"}, "fim": {"data": "2027-04-29"}}}
    SORT_DID = {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica",
                "descricao_literal": "O sorteio do tema para a Prova de Desempenho Didático ocorrerá na mesma data de aplicação da Prova Objetiva",
                "data": {"forma": "condicionada", "condicao_literal": "na mesma data de aplicação da Prova Objetiva"}}
    SORT_ESC = {"tipo_evento": "sorteio_tema", "etapa_ref": "escrita", "descricao_literal": TextoLongoDoSorteioEDosPortoes.SORTEIO,
                "data": {"forma": "condicionada", "condicao_literal": TextoLongoDoSorteioEDosPortoes.QUANDO}}
    PORTOES = {"tipo_evento": "outro", "descricao_literal": TextoLongoDoSorteioEDosPortoes.PORTOES, "data": fx("2027-01-24", "07:45")}

    def test_sorteio_no_dia_da_objetiva_traz_a_data_e_a_da_didatica(self):
        t = rodar_msgs(self.PROVAS + [self.DID, self.SORT_DID], dt.date(2026, 12, 25), dt.date(2026, 12, 24))[None]
        self.assertIn("• 24/01/2027 (domingo), na mesma data de aplicação da Prova Objetiva: O sorteio do tema para a Prova de Desempenho "
                      "Didático; a prova didática é em outra data: período provável de 19/04/2027 (segunda) a 29/04/2027 (quinta) (faltam 30 dias)", t)
        self.assertNotIn("a referência é", t)

    def test_sem_a_data_da_didatica_a_linha_nao_inventa(self):
        t = rodar_msgs(self.PROVAS + [self.SORT_DID], dt.date(2026, 12, 25), dt.date(2026, 12, 24))[None]
        self.assertIn("para a Prova de Desempenho Didático (faltam 30 dias)", t)

    def test_sorteio_minutos_antes_vai_depois_dos_portoes(self):
        t = rodar_msgs(self.PROVAS + [self.SORT_ESC, self.PORTOES], dt.date(2026, 12, 25), dt.date(2026, 12, 24))[None]
        self.assertLess(t.index("às 07:45"), t.index("às 07:50"))

    def test_sem_hora_de_inicio_fica_a_regra_do_edital(self):
        t = rodar_msgs(self.PROVAS + [self.SORT_ESC], dt.date(2026, 12, 25), dt.date(2026, 12, 24))[None]
        self.assertIn("• 10 minutos antes do início de aplicação das provas: O sorteio do tema para a Prova Dissertativa-Argumentativa (antes de:", t)

    def test_no_dia_da_prova_o_sorteio_ja_passou(self):
        for m in rodar_msgs(self.PROVAS + [self.SORT_ESC, self.PORTOES], dt.date(2027, 1, 24), dt.date(2027, 1, 23)).values():
            for l in m.split("\n"):
                if "07:50" in l:
                    self.assertIn(A.JA_PASSOU, l)


if __name__ == "__main__":
    unittest.main()


def jn(di, hi, df, hf):
    return {"forma": "janela", "inicio": {"data": di, "hora": hi}, "fim": {"data": df, "hora": hf}}


MEMORIAL_0611 = {"tipo_evento": "prova", "etapa_ref": "memorial", "descricao_literal": "Defesa de Memorial", "data": fx("2026-11-06", "08:00")}


class Conferencia0411(unittest.TestCase):
    """Conferência da fila de 04/11/2026: o corte de hoje (a rodada sai às 13h12) pela hora de início derrubava a janela
    em curso (UFBA 06, UFS 008) e o compromisso das 12:45 que vinha antes da prova das 13:00 (UFMG 1638); o resultado
    novo sem evento próprio não dizia a etapa nem o prazo de recurso, e o mesmo PDF em dois links dava duas fontes (UNESPAR 023)."""
    QUA, TER = dt.date(2026, 11, 4), dt.date(2026, 11, 3)

    def test_janela_em_curso_fica(self):  # UFBA 06, área 10, ev-0202
        evs = [{"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova didática",
                "data": jn("2026-11-04", "11:00", "2026-11-05", "18:00")}, MEMORIAL_0611]
        ls = linhas(rodar_msgs(evs, self.QUA, self.TER)[None])
        self.assertTrue(any("Prova didática" in l and "(é hoje)" in l for l in ls), ls)

    def test_compromisso_anterior_ao_corte_fica_marcado(self):  # UFMG 1638, ev-0034 e ev-0035
        evs = [{"tipo_evento": "sorteio_ordem", "etapa_ref": "didatica", "descricao_literal": "Sorteio da Ordem da Prova Didática; obrigatória a presença",
                "data": fx("2026-11-04", "12:45")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Realização da Prova Didática", "data": fx("2026-11-04", "13:00")},
               MEMORIAL_0611]
        ls = linhas(rodar_msgs(evs, self.QUA, self.TER)[None])
        sorteio = next(l for l in ls if "Sorteio da Ordem" in l)
        prova = next(l for l in ls if "Realização" in l)
        self.assertIn(A.JA_PASSOU, sorteio)
        self.assertIn("(é hoje)", prova)
        self.assertLess(ls.index(sorteio), ls.index(prova))

    def test_so_o_que_passou_hoje_sai(self):
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "descricao_literal": "Prova escrita", "data": jn("2026-11-04", "09:00", "2026-11-04", "13:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova didática", "data": fx("2026-11-05", "09:00")}, MEMORIAL_0611]
        ls = linhas(rodar_msgs(evs, self.QUA, self.TER)[None])
        self.assertFalse(any("Prova escrita" in l for l in ls), ls)
        self.assertTrue(any("Prova didática" in l for l in ls), ls)

    def test_poda_marca_e_e_idempotente(self):
        its = [{"tipo": "agendado", "data": self.QUA, "hora": "08:00", "texto": "a (é hoje)"},
               {"tipo": "agendado", "data": self.QUA, "hora": "", "fim_hoje": "23:59", "texto": "b (é hoje)"}]
        um = A.podar_hoje(its, self.QUA)
        self.assertEqual(um[0]["texto"], "a " + A.JA_PASSOU)
        self.assertEqual(A.podar_hoje(um, self.QUA)[0]["texto"], "a " + A.JA_PASSOU)
        self.assertEqual(um[1]["texto"], "b (é hoje)")
        self.assertEqual(A.podar_hoje(its[:1], self.QUA), [])

    def test_resultado_pelo_titulo_e_prazo_de_recurso(self):  # UNESPAR 023, Edital 052/2026
        a, b = "documentos/t/EDITAL 052 2026 preliminar Prova Escrita.pdf", "documentos/t/Edital n. 052-2026-CPPS.pdf"
        evs = [{"tipo_evento": "resultado", "etapa_ref": "escrita", "fase": "preliminar", "descricao_literal": "Resultado Preliminar da Prova Escrita",
                "data": {"forma": "condicionada", "condicao_literal": "a partir do dia 03/11/2026"}},
               {"tipo_evento": "recurso", "etapa_ref": "escrita", "descricao_literal": "recurso contra o resultado da Prova Escrita", "fonte": {"item": "4.21"},
                "data": {"forma": "relativa", "quantidade": 2, "unidade": "dias_uteis", "sentido": "apos",
                         "evento_ancora": "publicação do edital de resultado da Prova Escrita (resultado, escrita, preliminar)"}}]
        tri = [{"caminho": x, "sha256": "s", "tipo": "resultado_etapa", "pertence": {"valor": "sim"},
                "data_publicacao": {"valor": "2026-11-03"}, "escopo": {"valor": "geral"}} for x in (a, b)]
        m = rodar_msgs(evs, self.QUA, self.TER, triagem=tri)[None]
        ls = linhas(m)
        self.assertEqual(ls[0], "• Saiu o resultado preliminar da prova escrita")
        self.assertIn("Prazo de recurso: 2 dias úteis a contar da publicação deste resultado, em 03/11/2026 (terça), pelo item 4.21", ls[1])
        self.assertNotIn("de uma etapa", m)
        fonte = next(l for l in m.split("\n") if l.startswith("Fonte:"))
        self.assertEqual(fonte.count("052"), 1, fonte)


class Conferencia0411b(unittest.TestCase):
    """Pendências das conferências de 03 e 04/11/2026: a janela que começou ontem e termina hoje (UFS 008, sorteio do
    ponto), o resultado com hora marcada no dia de outro compromisso (UERJ 234, 237 e 250), o rótulo repetido do
    condicionado (UERJ 227), a regra geral do sorteio sem data quando o sorteio já está datado (UNILAB 14) e o aviso
    geral que chegava à área suspensa (UFBA 06, MED D99)."""
    QUA, TER = dt.date(2026, 11, 4), dt.date(2026, 11, 3)

    def test_janela_que_comecou_ontem_entra(self):  # UFS 008, área 03, ev-0050
        evs = [{"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "descricao_literal": "Sorteio do Ponto da Prova Didática (presença obrigatória)",
                "data": jn("2026-11-03", "08:30", "2026-11-04", "18:40")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova Didática (presença obrigatória)",
                "data": jn("2026-11-04", "08:30", "2026-11-05", "18:40")}, MEMORIAL_0611]
        ls = linhas(rodar_msgs(evs, self.QUA, self.TER)[None])
        s = next((l for l in ls if "Sorteio do Ponto" in l), None)
        self.assertIsNotNone(s, ls)
        self.assertIn("(é hoje)", s)

    def test_resultado_com_hora_no_dia_de_outro_compromisso(self):  # UERJ Seleção 2026/237, itens 11.1, p e q
        evs = [{"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "O) Prova de aula - 19/11/2026, às 9h", "data": fx("2026-11-11", "09:00")},
               {"tipo_evento": "resultado", "etapa_ref": "didatica", "descricao_literal": "P) Resultado da prova de aula - às 15h", "data": fx("2026-11-12", "15:00")},
               {"tipo_evento": "entrega_documento", "etapa_ref": "titulos", "descricao_literal": "Q) Entrega de Títulos e Trabalhos, imediatamente após o resultado da Prova de Aula",
                "data": fx("2026-11-12")}]
        ls = linhas(rodar_msgs(evs, self.QUA, self.TER)[None])
        self.assertTrue(any("P) Resultado da prova de aula" in l and "15:00" in l for l in ls), ls)
        # resultado sozinho, sem compromisso no mesmo dia, não entra pelo complemento
        ls2 = linhas(rodar_msgs(evs[:2], self.QUA, self.TER)[None])
        self.assertFalse(any("Resultado" in l for l in ls2), ls2)

    def test_condicionado_sem_rotulo_repetido(self):  # UERJ 227, ev-0014
        lit = "Divulgação da lista de pontos para a prova de aula - imediatamente após o resultado da prova escrita. Todos os candidatos deverão apresentar-se"
        evs = [{"tipo_evento": "outro", "etapa_ref": "didatica", "descricao_literal": lit,
                "data": {"forma": "condicionada", "condicao_literal": "Divulgação da lista de pontos para a prova de aula - imediatamente após o resultado da prova escrita."}},
               {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "descricao_literal": "Sorteio do ponto para a prova de aula", "data": fx("2026-11-06", "09:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova de aula", "data": fx("2026-11-06", "10:00")}]
        ls = linhas(rodar_msgs(evs, self.QUA, self.TER)[None])
        l = next(l for l in ls if "lista de pontos" in l)
        self.assertEqual(l.count("Divulgação da lista de pontos"), 1, l)
        self.assertEqual(A.linha_com_data("até 3 dias depois de X", "Entrega"), "até 3 dias depois de X: Entrega")

    def test_sorteio_condicionado_sai_quando_ja_ha_sorteio_datado(self):  # UNILAB 14, áreas 06, 07 e 09 (item 6.8.3)
        geral = {"tipo_evento": "sorteio_ordem", "etapa_ref": "didatica", "descricao_literal": "Serão realizados sorteios públicos",
                 "data": {"forma": "condicionada", "condicao_literal": "após a divulgação do resultado da prova escrita"}}
        datado = {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "escopo": ["06"], "descricao_literal": "Sorteio do ponto (tema)",
                  "estado": "vigente", "data": fx("2026-11-09", "09:00")}
        self.assertTrue(A.sorteio_ja_datado(dict(geral, estado="vigente"), [datado], "06"))
        self.assertFalse(A.sorteio_ja_datado(dict(geral, estado="vigente"), [datado], "07"))
        relativo = dict(geral, estado="vigente", data={"forma": "relativa", "quantidade": 2, "unidade": "horas", "sentido": "antes"})
        self.assertFalse(A.sorteio_ja_datado(relativo, [datado], "06"))  # UFBA 06: "2 horas antes da sua apresentação" fica
        # conferência de 13/12/2026, UFG 22, área 07: a regra geral de um sorteio só, antes do primeiro candidato, sai
        # quando a área já tem o sorteio datado; a de outra área, sem sorteio datado, fica
        unico = dict(geral, estado="vigente", descricao_literal="Sorteio do ponto da prova didática pela Banca Examinadora, "
                     "com a antecedência mínima de 24 horas do início da prova pelo primeiro candidato",
                     data={"forma": "relativa", "quantidade": 24, "unidade": "horas", "sentido": "antes",
                           "evento_ancora": "início da prova didática pelo primeiro candidato"})
        self.assertTrue(A.sorteio_ja_datado(unico, [datado], "06"))
        self.assertFalse(A.sorteio_ja_datado(unico, [datado], "07"))
        por_candidato = dict(unico, descricao_literal="Sorteio do ponto 24 horas antes do início da prova de cada candidato")
        self.assertFalse(A.sorteio_ja_datado(por_candidato, [datado], "06"))

    def test_aviso_geral_nao_vai_a_area_suspensa(self):  # UFBA 06, MED D99 (área 18), suspensa em 26/10
        c = {"sigla": "TESTE", "numero_edital": "1/2026", "_areas": {"01": "Área 01", "18": "Área 18"}, "_triagem": [], "_titulos": {},
             "eventos": [{"tipo_evento": "suspensao", "escopo": ["18"], "estado": "vigente", "data": fx("2026-10-26")}]}
        item = {"tipo": "agendado", "data": dt.date(2026, 11, 6), "hora": "", "texto": "06/11/2026 (sexta): Período das provas (faltam 2 dias)", "fonte": {}}
        fila, _ = A.montar_fila({"t": c}, {("t", None): [item], ("t", "01"): [dict(item)]}, self.QUA, False)
        self.assertIn("exceto a área 18 (suspensa ou cancelada)", fila)


class Conferencia0911(unittest.TestCase):
    """Conferência de 09/11/2026, UNILAB 14, áreas 06 e 09."""
    VAGAS = [{"codigo": {"numero": "06"}, "area_conhecimento": "Saúde da Mulher"},
             {"codigo": {"numero": "05"}, "area_conhecimento": "Medicina Baseada em Evidências"}]
    EVS = [{"id": "ev-0001", "estado": "vigente", "escopo": ["06"], "tipo_evento": "sorteio_tema", "etapa_ref": "didatica",
            "descricao_literal": "Sorteio do ponto da prova didática, por videochamada", "data": jan("2026-11-09", "2026-11-09", "09:00", "14:00")},
           {"id": "ev-0002", "estado": "vigente", "escopo": ["06"], "tipo_evento": "prova", "etapa_ref": "didatica",
            "descricao_literal": "Prova didática", "data": fx("2026-11-10", "09:00")}]

    def vigia(self, v, registro):
        os.makedirs(os.path.join(v, "extracoes", "t"), exist_ok=True); os.makedirs(os.path.join(v, "_vigia"), exist_ok=True)
        json.dump({"sigla": "TESTE", "eventos": self.EVS, "vagas": self.VAGAS}, open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w"))
        json.dump({"docs": registro}, open(os.path.join(v, "_vigia", "registro.json"), "w"))

    def textos(self, avisos, area):
        return [x["texto"] for x in avisos.get(("t", area), []) + avisos.get(("t", None), []) if x["tipo"] == "agendado"]

    def test_gatilho_de_rodada_retida_e_recuperado(self):
        pend = {"u": {"status": "enviado", "tipo_provavel": "cronograma", "texto": "Cronograma de Atividades",
                      "caminho": "documentos/t/c.pdf", "primeira_vez": "2026-11-08 07:00:00", "concursos": {"t": {}}}}
        with tempfile.TemporaryDirectory() as v:
            self.vigia(v, pend)
            _, _, avisos, rel, estado, _ = A.executar(v, dt.date(2026, 11, 8), {"gerado_em": "2026-11-06", "concursos": {}})
            self.assertFalse(self.textos(avisos, "06"))  # retido: o documento sem área segura o concurso todo
            self.assertEqual(estado["concursos"]["t"]["_meta"]["retido"], {"dias": ["2026-11-07", "2026-11-08"], "areas": None})
            self.vigia(v, {})  # o extrator leu o cronograma; nada pendente
            _, _, avisos, _, estado2, _ = A.executar(v, dt.date(2026, 11, 9), estado)
        ts = self.textos(avisos, "06")
        self.assertTrue(any("10/11/2026" in x and "Prova didática" in x for x in ts), ts)  # aviso de 2 dias, de 08/11
        self.assertTrue(any("Sorteio do ponto" in x for x in ts), ts)  # véspera, de 08/11
        self.assertNotIn("retido", estado2["concursos"]["t"]["_meta"])

    def test_sem_retencao_antes_nada_e_recuperado(self):
        with tempfile.TemporaryDirectory() as v:
            self.vigia(v, {})
            _, _, avisos, _, _, _ = A.executar(v, dt.date(2026, 11, 9), {"gerado_em": "2026-11-08", "concursos": {}})
        self.assertFalse(any("Prova didática" in x for x in self.textos(avisos, "06")))  # o aviso era de 08/11, já enviado

    def test_documento_novo_leva_os_compromissos_de_hoje_e_amanha(self):
        evs = [{"tipo_evento": "resultado", "etapa_ref": "escrita", "descricao_literal": "Resultado final da prova escrita", "data": fx("2026-11-06", "18:00")},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "descricao_literal": "Prova didática", "data": fx("2026-11-10", "09:00")},
               {"tipo_evento": "prova", "etapa_ref": "pratica", "descricao_literal": "Prova prática", "data": fx("2026-11-12", "09:00")}]
        base = [{"tipo": "documento", "doc": "documentos/t/r.pdf", "texto": "saiu o resultado final da prova escrita", "fonte": {}}]
        c = {"eventos": [dict(e, id=f"ev-{k:04d}", estado="vigente", escopo="geral") for k, e in enumerate(evs, 1)]}
        avisos = {("t", None): list(base)}
        A.completar(avisos, "t", c, dt.date(2026, 11, 9), lambda esc, e=None: [None], {}, None, {}, set())
        ts = [x["texto"] for x in avisos[("t", None)] if x["tipo"] == "agendado"]
        self.assertTrue(any("Prova didática" in x for x in ts), ts)
        self.assertFalse(any("Prova prática" in x for x in ts), ts)  # depois de amanhã: fica para os avisos agendados


class ReservaDeVagas(unittest.TestCase):
    """Seção 19/24 (10/12/2026). IFMG 1077: a lista das inscrições nas modalidades de reserva de vagas e o recurso contra
    ela iam a todos os alunos. O texto cujo assunto é a própria reserva de vagas é "só cota", com a modalidade quando
    o texto a cita, e continua indo a todos quando mistura outra etapa, o atendimento especial ou a distribuição das
    vagas entre as áreas."""
    LISTA = {"tipo_evento": "outro", "data": fx("2026-11-30"), "descricao_literal":
             "Publicação da lista referente às inscrições nas modalidades de reserva de vagas (deferimento parcial ou "
             "indeferimento do pedido de reserva)"}
    RECURSO = {"tipo_evento": "recurso", "data": jan("2026-12-01", "2026-12-02", "10:00", "18:00"), "descricao_literal":
               "Recurso contra o resultado da lista de inscrições nas modalidades de reserva de vagas: início em "
               "01/12/2026, às 10h, e encerramento em 02/12/2026, às 18h"}

    def test_lista_e_recurso_da_reserva_sao_so_cota(self):  # IFMG 1077, ev-0059 e ev-0060
        self.assertTrue(A.so_cota(self.LISTA))
        self.assertTrue(A.so_cota(self.RECURSO))
        self.assertEqual(A.modalidades_cota(self.LISTA["descricao_literal"]), [])  # não cita modalidade: todo cotista

    def test_lista_de_inscritos_nas_vagas_reservadas(self):  # IFMT 03, UNCISAL 01, UFSCar 004
        h = "homologacao_inscricoes"
        lit = "LISTAGEM PRELIMINAR DE INSCRITOS NAS VAGAS RESERVADAS DE PESSOAS INDÍGENAS"
        self.assertTrue(A.so_cota({"tipo_evento": h, "descricao_literal": lit}))
        self.assertEqual(A.modalidades_cota(lit), ["indigenas"])
        self.assertTrue(A.so_cota({"tipo_evento": h, "descricao_literal": "relação provisória dos candidatos com a inscrição "
                                   "deferida para concorrer às vagas reservadas às pessoas com deficiência (data prevista)"}))
        self.assertTrue(A.so_cota({"tipo_evento": h, "descricao_literal": "As listagens das pessoas que, no ato da inscrição, "
                                   "optaram por concorrer às vagas reservadas às cotas étnico-raciais"}))
        self.assertTrue(A.so_cota({"tipo_evento": h, "descricao_literal": "listagem cotas para pessoas com deficiência"}))

    def test_desistencia_laudo_e_declaracao_por_engano(self):  # UNILAB 14 e 15, IFG 02, UFMA 400, UFRA 10, UFRN 058
        self.assertTrue(A.so_cota({"tipo_evento": "outro", "descricao_literal":
            "Prazo para desistir de concorrer à reserva de vagas para pessoas pretas, pardas, indígenas e quilombolas: "
            "requerimento ao e-mail da unidade/subunidade disponibilizado para inscrição (inscricoesics@unilab.edu.br), até "
            "as 17 (dezessete) horas do último dia do período de inscrição (item 5.17)"}))
        self.assertTrue(A.so_cota({"tipo_evento": "outro", "descricao_literal":
            "Período para envio de laudo médico para concorrer à vaga reservada PCD (Anexo I - Cronograma Previsto)"}))
        self.assertTrue(A.so_cota({"tipo_evento": "outro", "descricao_literal":
            "Entrega, até o último dia do período de inscrições, da documentação comprobatória da deficiência, para quem "
            "concorre às vagas reservadas a pessoas com deficiência"}))
        self.assertTrue(A.so_cota({"tipo_evento": "recurso", "descricao_literal":
            "Prazo de recurso para os candidatos que se declararam erroneamente na condição de cotista"}))

    def test_reserva_que_mistura_vai_a_todos(self):
        # UNEB 085 e UFRPE 21: atendimento especial no mesmo aviso
        self.assertFalse(A.so_cota({"tipo_evento": "recurso", "descricao_literal":
                                    "Recursos contra o resultado preliminar das inscrições, vagas reservadas e atendimento especial"}))
        self.assertFalse(A.so_cota({"tipo_evento": "outro", "descricao_literal":
                                    "Período de solicitação de Cotas (PPPIQ e PCD) e/ou solicitação de Atendimento Especializado"}))
        # IFMT 03, ev-0094: o indeferimento das inscrições vale para todos
        self.assertFalse(A.so_cota({"tipo_evento": "recurso", "descricao_literal":
                                    "Recurso contra o indeferimento das inscrições e contra o indeferimento de pedido para "
                                    "concorrer na condição de cotista racial, indígena, quilombola, pessoa com deficiência (PcD)"}))
        # UFCA 63 e UFTM 28: a distribuição das vagas reservadas entre as áreas interessa a todos
        self.assertFalse(A.so_cota({"tipo_evento": "outro", "descricao_literal":
                                    "Divulgação da Ata do Sorteio Público e da Nota Informativa com a distribuição das vagas reservadas"}))
        self.assertFalse(A.so_cota({"tipo_evento": "outro", "descricao_literal": "Publicação das lotações contempladas por cotas no sorteio."}))
        # UERJ: cota de hipossuficiência econômica não é modalidade do perfil
        self.assertFalse(A.so_cota({"tipo_evento": "outro", "descricao_literal":
                                    "Envio da documentação do item 3.7.2 (cota de hipossuficiência econômica)"}))
        # o tipo decide: inscrição, sorteio da reserva e resultado do concurso não são "só cota"
        self.assertFalse(A.so_cota({"tipo_evento": "inscricao", "descricao_literal": "Inscrições para as vagas reservadas"}))
        self.assertFalse(A.so_cota({"tipo_evento": "sorteio_reserva", "descricao_literal": "Sorteio público - Reserva de vagas"}))
        self.assertFalse(A.so_cota({"tipo_evento": "resultado_final", "descricao_literal":
                                    "Resultado Final com divulgação da Distribuição da Reserva de Vagas"}))

    def test_titulo_da_lista_da_reserva_e_so_cota(self):
        self.assertTrue(A.titulo_so_cota("Lista de inscrições nas modalidades de reserva de vagas"))
        self.assertFalse(A.titulo_so_cota("Lista de inscrições deferidas (ampla concorrência e reserva de vagas)"))

    def test_quem_nao_marcou_cota_nao_recebe(self):  # IFMG 1077: 28/11 (dois dias antes da lista) e 01/12 (recurso)
        c, avisos = rodar_avisos([self.LISTA], dt.date(2026, 11, 28), dt.date(2026, 11, 27))
        itens = avisos[("t", None)]
        self.assertEqual(len(itens), 1)
        self.assertEqual(A.itens_do_publico(itens, False), [])
        self.assertEqual(len(A.itens_do_publico(itens, ["pcd"])), 1)  # sem modalidade no texto: todo cotista recebe
        c, avisos = rodar_avisos([self.RECURSO], dt.date(2026, 12, 1), dt.date(2026, 11, 30))
        itens = avisos[("t", None)]
        self.assertTrue(itens and all(x.get("so_cota") for x in itens))
        self.assertIsNone(A.mensagem_do_perfil(c["t"], None, itens, dt.date(2026, 12, 1), {"id": "p1", "cota": False}))


class NomeSemNumero(unittest.TestCase):
    """Seção 19/24 (10/12/2026): UFSJ, UERJ SEI 005868 e UENF LAMAV não têm número de edital em nenhum documento."""

    def test_sem_numero_usa_a_data_do_edital(self):
        ufsj = {"_slug": "ufsj-2026", "sigla": {"valor": "UFSJ"}, "numero_edital": None,
                "data_ato": {"valor": "2026-08-25"}, "data_publicacao": {"valor": "2026-08-26"}}
        self.assertEqual(A.nome_concurso(ufsj), "UFSJ (edital de 25/08/2026)")
        uerj = {"_slug": "uerj-sei005868-2026", "sigla": {"valor": "UERJ"}, "numero_edital": None,
                "data_ato": None, "data_publicacao": {"valor": "2026-09-29"}}
        self.assertEqual(A.nome_concurso(uerj), "UERJ (edital de 29/09/2026)")

    def test_numero_e_numero_do_slug_continuam_antes_da_data(self):
        c = {"_slug": "ifmg-1077-2026", "sigla": {"valor": "IFMG"}, "numero_edital": {"valor": "1077/2026"},
             "data_ato": {"valor": "2026-10-01"}}
        self.assertEqual(A.nome_concurso(c), "IFMG 1077/2026")
        c = {"_slug": "uerj-1860-2026", "sigla": {"valor": "UERJ"}, "numero_edital": None, "data_publicacao": {"valor": "2026-11-03"}}
        self.assertEqual(A.nome_concurso(c), "UERJ 1860/2026")
        self.assertEqual(A.nome_concurso({"_slug": "x-2026", "sigla": {"valor": "X"}}), "X")  # sem data: só a sigla


class Conferencia1312(unittest.TestCase):
    """Conferência dos avisos de 13/12/2026."""

    def test_corte_nao_deixa_parentese_aberto(self):  # USP RH 038
        t = ("Realização da prova prática, em data a ser definida entre os dias 12/01 e 15/01/2027, em horário a ser previamente "
             "anunciado na Área do Candidato (local, data e horário a definir), exclusivamente na cidade de São Paulo")
        for n in (70, 180):
            r = A.corta(t, n)
            self.assertEqual(r.count("("), r.count(")"), r)

    def test_eliminacao_cortada_vira_marca(self):  # UFG 22, Ato de Instalação
        lit = ("Sessão Pública do Ato de Instalação do Concurso (14/12/2026, Das 08h às 08:30h); presença obrigatória: o candidato "
               "ou seu representante legal, com procuração pública, que não comparecer ao Ato de Instalação e/ou não entregar a Ficha "
               "de Inscrição e o Termo de Compromisso estará eliminado do concurso")
        self.assertTrue(A.rotulo({"tipo_evento": "outro", "descricao_literal": lit}).endswith("(sob pena de eliminação)"))
        self.assertNotIn("sob pena", A.rotulo({"tipo_evento": "resultado", "descricao_literal": "Resultado preliminar da prova escrita"}))

    def test_codigo_interno_sai(self):  # UFV 57 e 59
        r = A.rotulo({"tipo_evento": "resultado", "descricao_literal": "Resultado; cabe recurso em 24 horas da divulgação (ev-0015)"})
        self.assertNotIn("ev-0015", r)

    def test_recurso_vencido(self):  # UFV 57 e 59
        q = {"data": fx("2026-12-08")}
        r = "Prova de Didática - Resultado (quatro aprovados); cabe recurso em 24 horas da divulgação no sítio"
        self.assertEqual(A.sem_recurso_vencido(r, q, dt.date(2026, 12, 13)),
                         "Prova de Didática - Resultado (quatro aprovados); o prazo de recurso (24 horas) já terminou")
        self.assertEqual(A.sem_recurso_vencido(r, q, dt.date(2026, 12, 9)), r)
        u = "Resultado; cabe recurso em 2 dias úteis"
        self.assertEqual(A.sem_recurso_vencido(u, {"data": fx("2026-12-11")}, dt.date(2026, 12, 15)), u)  # sexta + 2 úteis = terça
        self.assertIn("já terminou", A.sem_recurso_vencido(u, {"data": fx("2026-12-11")}, dt.date(2026, 12, 16)))

    def test_linha_gemea(self):  # UFRPE 21
        d = dt.date(2026, 12, 14)
        a = {"data": d, "hora": "08:00", "texto": "14/12/2026 (segunda), às 08:00: FECHAMENTO DO ACESSO AO LOCAL DO SORTEIO às 8 horas. Sorteio dos Turnos"}
        b = {"data": d, "hora": "08:00", "texto": "14/12/2026 (segunda), às 08:00: Fechamento do acesso ao local do sorteio às 8 horas (Sorteio); será eliminado..."}
        c = {"data": d, "hora": "08:00", "texto": "14/12/2026 (segunda), às 08:00: Comparecimento obrigatório antes da prova objetiva"}
        e = {"data": d, "hora": "08:00", "texto": "14/12/2026 (segunda), às 08:00: Comparecimento obrigatório antes da prova dissertativa"}
        self.assertEqual(A.sem_linha_gemea([a, b, c, e]), [b, c, e])


class InscricaoEmDoisPeriodos(unittest.TestCase):
    """Conferência de 17/12/2026, UNESP 102/2026: o fim do primeiro período saía como "fim das inscrições"."""

    def ev(self, lit, i, f):
        return {"id": "ev-1", "tipo_evento": "inscricao", "etapa_ref": None, "fase": None, "escopo": "geral",
                "estado": "vigente", "descricao_literal": lit, "data": jan(i, f, "09:00", "17:00")}

    def test_fim_do_primeiro_periodo(self):
        e = self.ev("Inscrições via internet: primeiro período, das 17h00 de 03/12/2026 às 17h00 do dia 17/12/2026",
                    "2026-12-03", "2026-12-17")
        it = A.item_agendado(e, "fim", dt.date(2026, 12, 17), dt.date(2026, 12, 17), {})
        self.assertIn("fim do primeiro período de inscrições", it["texto"])
        self.assertNotIn("fim das inscrições", it["texto"])

    def test_abertura_do_segundo_periodo(self):
        e = self.ev("Inscrições via internet: segundo período, de 09h00 do dia 04/01/2027", "2027-01-04", "2027-02-02")
        it = A.item_agendado(e, "ini", dt.date(2027, 1, 4), dt.date(2027, 1, 4), {})
        self.assertIn("abertura do segundo período de inscrições", it["texto"])

    def test_periodo_unico_continua_igual(self):
        e = self.ev("Inscrições via internet", "2026-12-03", "2026-12-17")
        it = A.item_agendado(e, "fim", dt.date(2026, 12, 17), dt.date(2026, 12, 17), {})
        self.assertIn("fim das inscrições", it["texto"])


class Conferencia2812(unittest.TestCase):
    """Os 17 textos confusos da conferência dos avisos de 28/12/2026."""
    H28 = dt.date(2026, 12, 28)

    # Grupo 1: janela que sai partida ou sem o começo
    def test_abertura_e_fim_da_mesma_janela_numa_linha_so(self):  # UFMS 137, conferência de 28/12/2026
        ev = [{"tipo_evento": "recurso", "data": jan("2026-12-28", "2026-12-29"),
               "descricao_literal": "Período de recurso do resultado preliminar da análise das inscrições"}]
        ls = rodar(ev, self.H28, dt.date(2026, 12, 27))
        self.assertEqual(len(ls), 1, ls)
        self.assertTrue(ls[0].startswith("de 28/12/2026 (segunda) a 29/12/2026 (terça): Período de recurso"), ls)
        self.assertTrue(ls[0].endswith("(abre hoje; termina amanhã)"), ls)
        self.assertNotIn("último dia", ls[0])

    def test_janela_que_ainda_nao_abriu_sai_com_o_inicio(self):  # UNIFEI 59, área 24, conferência de 28/12/2026
        ev = [{"tipo_evento": "entrega_documento", "etapa_ref": "didatica",
               "data": jan("2027-01-11", "2027-01-12", "08:30", "08:30"),
               "descricao_literal": "Envio do plano de aula por e-mail, exclusivamente neste período"}]
        ls = rodar(ev, self.H28, dt.date(2026, 12, 27))  # 15 dias antes do fim
        self.assertEqual(ls, ["de 11/01/2027 (segunda), às 08:30 a 12/01/2027 (terça), até 08:30: Envio do plano de aula por e-mail, "
                              "exclusivamente neste período (abre em 14 dias; termina em 15 dias)"])

    def test_janela_ja_aberta_continua_ultimo_dia(self):  # a regra antiga vale quando o início já passou
        ev = [{"tipo_evento": "entrega_documento", "etapa_ref": "titulos", "data": jan("2026-12-20", "2027-01-04", None, "17:00"),
               "descricao_literal": "Envio dos títulos pelo sistema"}]
        ls = rodar(ev, self.H28, dt.date(2026, 12, 27))  # 7 dias antes do fim
        self.assertEqual(ls, ["04/01/2027 (segunda), até 17:00: último dia: Envio dos títulos pelo sistema (faltam 7 dias)"])

    # Grupo 2: prazo ligado à inscrição que está na agenda e não saía na mensagem
    def test_abertura_das_inscricoes_leva_a_isencao_e_o_pagamento(self):  # UFR 19, conferência de 28/12/2026
        evs = [{"tipo_evento": "inscricao", "descricao_literal": "Período para realização de inscrição", "data": jan("2026-12-28", "2027-01-25")},
               {"tipo_evento": "isencao_pedido", "descricao_literal": "Período para solicitação de isenção da taxa de inscrição",
                "data": jan("2026-12-28", "2027-01-01")},
               {"tipo_evento": "pagamento", "descricao_literal": "Data limite para pagamento da taxa de inscrição", "data": fx("2027-01-25")},
               {"tipo_evento": "entrega_documento", "etapa_ref": "titulos", "descricao_literal": "Inserção dos títulos no sistema",
                "data": jan("2027-01-10", "2027-01-20")}]
        ls = linhas(rodar_msgs(evs, self.H28, dt.date(2026, 12, 27))[None])
        self.assertEqual(len(ls), 3, ls)  # a entrega dos títulos não é do pedido de inscrição e fica de fora
        self.assertTrue(ls[0].endswith("abertura das inscrições (é hoje)"), ls)
        self.assertTrue(any("de 28/12/2026 (segunda) a 01/01/2027 (sexta): Período para solicitação de isenção" in l for l in ls), ls)
        self.assertTrue(any(l.startswith("• 25/01/2027 (segunda): último dia: Data limite para pagamento") for l in ls), ls)

    def test_fim_das_inscricoes_leva_o_pagamento_do_mesmo_dia(self):  # UFLA 144 e UNESP 821 (FCA), conferência de 28/12/2026
        evs = [{"tipo_evento": "inscricao", "descricao_literal": "período de inscrição", "data": jan("2026-12-04", "2027-01-04", None, "17:00")},
               {"tipo_evento": "pagamento", "descricao_literal": "pagamento da taxa de inscrição, impreterivelmente",
                "data": fx("2027-01-04", "17:00")},
               {"tipo_evento": "pagamento", "descricao_literal": "segunda via do boleto", "data": fx("2027-01-06")}]
        ls = linhas(rodar_msgs(evs, self.H28, dt.date(2026, 12, 27))[None])  # 7 dias antes do fim das inscrições
        self.assertEqual(ls, ["• 04/01/2027 (segunda), até 17:00: fim das inscrições (faltam 7 dias)",
                              "• 04/01/2027 (segunda), até 17:00: último dia: Pagamento da taxa de inscrição, impreterivelmente (faltam 7 dias)"])

    def test_documento_do_pedido_leva_o_fim_das_inscricoes(self):  # IME-USP 038, conferência de 28/12/2026
        evs = [{"tipo_evento": "inscricao", "descricao_literal": "inscrições ao concurso", "data": jan("2026-07-17", "2027-01-12", "09:00", "17:00")},
               {"tipo_evento": "entrega_documento", "etapa_ref": "memorial", "data": jan("2026-07-17", "2027-01-12", "09:00", "17:00"),
                "descricao_literal": "anexar, no pedido de inscrição, o memorial circunstanciado"}]
        ls = linhas(rodar_msgs(evs, self.H28, dt.date(2026, 12, 27))[None])  # 15 dias antes do fim da entrega
        self.assertEqual(len(ls), 2, ls)
        self.assertIn("• 12/01/2027 (terça), até 17:00: fim das inscrições; confira no edital a lista completa dos documentos "
                      "do pedido de inscrição (faltam 15 dias)", ls)

    # Grupo 3: regra relativa sem data, sem explicação ou junto da data já marcada
    REGRA_UFG = {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica",
                 "data": {"forma": "relativa", "quantidade": 24, "unidade": "horas", "sentido": "antes",
                          "evento_ancora": "início da prova didática pelo primeiro candidato (prova)"},
                 "descricao_literal": "Sorteio do ponto da prova didática pela Banca Examinadora, com a antecedência mínima de 24 horas "
                                      "do início da prova pelo primeiro candidato"}

    def test_sorteio_relativo_sai_com_a_data_calculada_e_ate(self):  # UFG 22, áreas 09, 25 e 26, conferência de 28/12/2026
        evs = [self.REGRA_UFG, {"tipo_evento": "prova", "etapa_ref": "didatica", "data": fx("2027-01-26", "08:30"),
                                "descricao_literal": "Prova Didática (26/01/2027, 8h30)"}]
        ls = linhas(rodar_msgs(evs, dt.date(2026, 12, 27), dt.date(2026, 12, 26))[None])  # 30 dias antes da prova
        self.assertTrue(ls[0].startswith("• até 25/01/2027 (segunda), 08:30: Sorteio do ponto da prova didática"), ls)
        self.assertIn("antecedência mínima de 24 horas antes da prova, em 26/01/2027 (terça), às 08:30; o sorteio pode ser antes", ls[0])
        self.assertTrue(ls[1].startswith("• 26/01/2027 (terça), às 08:30: Prova Didática"), ls)

    def test_sorteio_relativo_com_a_prova_so_no_periodo_diz_o_dia_mais_proximo(self):  # USP RH 038, conferência de 28/12/2026
        evs = [{"tipo_evento": "sorteio_tema", "etapa_ref": "didatica",
                "data": {"forma": "relativa", "quantidade": 24, "unidade": "horas", "sentido": "antes",
                         "evento_ancora": "início das apresentações da prova prática (prova)"},
                "descricao_literal": "Sorteio de um tema, realizado com 24 horas de antecedência do início das apresentações"},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "data": jan("2027-01-12", "2027-01-15"),
                "descricao_literal": "Realização da prova prática, em data a ser definida entre os dias 12/01 e 15/01/2027"}]
        ls = linhas(rodar_msgs(evs, self.H28, dt.date(2026, 12, 27))[None])  # 15 dias antes
        s = next(l for l in ls if "Sorteio de um tema" in l)
        self.assertIn("(a prova pode começar em 12/01/2027 (terça); nesse caso, o sorteio é em 11/01/2027 (segunda))", s)
        self.assertFalse(ls[0].startswith("• 24 horas antes"), ls)  # a regra sem data própria não abre a mensagem

    def test_sorteio_por_candidato_continua_sem_conta(self):  # UFC 50: "24 horas antes da prova de cada candidato"
        e = dict(self.REGRA_UFG, descricao_literal="Sorteio individual do tema, 24 horas antes da prova de cada candidato")
        p = {"tipo_evento": "prova", "etapa_ref": "didatica", "estado": "vigente", "escopo": "geral", "data": fx("2027-01-26", "08:30")}
        self.assertIsNone(A.sorteio_relativo_datado(dict(e, estado="vigente", escopo="geral"), p, [p], None))

    def test_regra_geral_da_primeira_prova_cai_com_o_sorteio_marcado(self):  # UFVJM 101, áreas 101.1 e 101.2, conferência de 28/12/2026
        evs = [{"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "descricao_literal": "Sorteio do tema da prova didática, em sessão pública",
                "data": {"forma": "relativa", "quantidade": 24, "unidade": "horas", "sentido": "antes",
                         "evento_ancora": "realização da primeira prova didática (prova, didatica)"}},
               {"tipo_evento": "sorteio_tema", "etapa_ref": "didatica", "data": fx("2027-01-25", "09:00"),
                "descricao_literal": "Sorteio do tema da prova didática, com presença obrigatória"},
               {"tipo_evento": "prova", "etapa_ref": "didatica", "data": fx("2027-01-27", "09:00"), "descricao_literal": "Prova didática (24h após sorteio)"}]
        ls = linhas(rodar_msgs(evs, self.H28, dt.date(2026, 12, 27))[None])
        self.assertEqual(sum("Sorteio do tema" in l for l in ls), 1, ls)
        self.assertFalse(any("24 horas antes" in l for l in ls), ls)

    def test_onde_sai_o_horario_nao_some_no_corte_e_a_regra_nao_abre_a_mensagem(self):  # UFG 22, áreas 09, 22, 25 e 26
        lit = ("Sorteio do ponto da prova escrita (único para todos os candidatos) ou da teórico-prática (único para o mesmo dia), com a "
               "antecedência especificada nas normas complementares de cada área (Resolução CONSUNI nº 99/2021, art. 19, § 2º, e art. 20, § 1º); "
               "os horários são divulgados no ato de instalação (art. 13, § 2º)")
        self.assertIn("(os horários são divulgados no ato de instalação)", A.rotulo({"tipo_evento": "sorteio_tema", "descricao_literal": lit}))
        evs = [{"tipo_evento": "sorteio_tema", "etapa_ref": "escrita", "descricao_literal": lit,
                "data": {"forma": "condicionada", "condicao_literal": "com a antecedência especificada nas normas complementares do concurso"}},
               {"tipo_evento": "prova", "etapa_ref": "escrita", "data": fx("2027-01-12", "13:00"), "descricao_literal": "Prova Escrita (12/01/2027, 13h)"}]
        ls = linhas(rodar_msgs(evs, self.H28, dt.date(2026, 12, 27))[None])  # 15 dias antes
        self.assertTrue(ls[0].startswith("• 12/01/2027 (terça), às 13:00: Prova Escrita"), ls)
        self.assertTrue(ls[1].startswith("• com a antecedência especificada"), ls)

    # Grupo 4: descrição cortada pela marca de previsão
    def test_marca_de_previsao_longa_nao_corta_a_etapa_nem_a_presenca(self):  # UFVJM 101, áreas 101.1 e 101.2, conferência de 28/12/2026
        marca = (" (cronograma previsto, que poderá ser alterado mediante divulgação de atualização com antecedência mínima de 10 dias "
                 "úteis da realização da prova)")
        r = A.rotulo({"tipo_evento": "outro", "descricao_literal":
                      "Sessão de Abertura da prova didática, com presença obrigatória; o candidato deverá comparecer nas datas e horários "
                      "estabelecidos, incluindo a sessão de abertura e os sorteios, e o não comparecimento ou o atraso implicará eliminação "
                      "(2.4 das Instruções Específicas)" + marca})
        self.assertTrue(r.startswith("Sessão de Abertura da prova didática, com presença obrigatória"), r)
        self.assertIn("(sob pena de eliminação)", r)
        self.assertTrue(r.endswith("(cronograma previsto)"), r)
        # a descrição curta com a mesma marca continua inteira, como antes
        curto = "Sorteio do tema da prova didática, com presença obrigatória" + marca
        self.assertEqual(A.rotulo({"tipo_evento": "sorteio_tema", "descricao_literal": curto}), curto)

    # Grupo 5: anexo republicado por retificação já conhecida
    def test_anexos_republicados_dizem_qual_retificacao_e_saem_juntos(self):  # UFMT 02, conferência de 28/12/2026
        def doc(cam, sha, nl, tipo="retificacao"):
            return {"caminho": cam, "sha256": sha, "tipo": tipo, "pertence": {"valor": "sim"}, "escopo": {"valor": "geral"},
                    "data_publicacao": {"valor": "2026-12-24"}, "numero_literal": {"valor": nl}}
        tri = [doc("ret6.pdf", "r", "Edital n.º 02/2026 (retificado pelo Edital de retificação nº 6/PROGEP/UFMT/2026)"),
               doc("anexo3.pdf", "a", "Anexo III - Conteúdo Programático (retificado pelo Edital de Retificação nº 6/PROGEP/UFMT/2026)"),
               doc("anexo5.pdf", "b", "Anexo V - Temas para a Prova Didática (retificado pelo Edital de Retificação nº 6/PROGEP/UFMT/2026)")]
        with tempfile.TemporaryDirectory() as v:
            os.makedirs(os.path.join(v, "extracoes", "t"))
            json.dump({"sigla": "TESTE", "numero_edital": "2/2026", "eventos": []}, open(os.path.join(v, "extracoes", "t", "concurso-t.json"), "w"))
            json.dump(tri, open(os.path.join(v, "extracoes", "t", "triagem-t.json"), "w"))
            ant = {"gerado_em": "2026-12-27", "concursos": {"t": {"docs": {"ret6.pdf": "r"}, "eventos": {}}}}  # a retificação já era conhecida
            concursos, _, avisos, _, _, _ = A.executar(v, self.H28, ant)
            m = A.mensagem(concursos["t"], None, avisos[("t", None)], self.H28)
        self.assertNotIn("Saiu uma retificação", m)
        self.assertEqual(m.count("Novos documentos publicados: "), 1, m)
        self.assertIn("Anexo III - Conteúdo Programático", m.split("\n")[2])
        self.assertIn("; Anexo V - Temas para a Prova Didática", m.split("\n")[2])
        self.assertIn("• São as versões destes anexos atualizadas pela Retificação nº 6, publicada em 24/12/2026; não é uma retificação nova", m)

    def test_numero_da_retificacao_do_anexo(self):
        self.assertEqual(A.anexo_de_retificacao("Anexo I - Quadro de Vagas (retificação 05)"), "5")
        self.assertIsNone(A.anexo_de_retificacao("Edital n.º 02/2026 (retificado pelo Edital de retificação nº 6)"))
        self.assertIsNone(A.anexo_de_retificacao("Anexo IV – Conteúdo Programático Comum para Todas as Áreas"))

    # Grupo 6: outro dia da mesma etapa fora da janela de antecedência
    def test_segundo_dia_da_prova_entra_com_o_primeiro_que_veio_pelo_complemento(self):  # UFCSPA 118, área 02, conferência de 28/12/2026
        def did(dia, quem):
            return {"tipo_evento": "prova", "etapa_ref": "didatica", "escopo": ["02"], "data": jan(dia, dia, "09:00", "18:00"),
                    "descricao_literal": f"Prova Didática no horário de cada candidato, {quem}"}
        evs = [did("2027-01-26", "candidatos 01 a 08"), did("2027-01-28", "candidatos 09 a 15"),
               {"tipo_evento": "prova", "etapa_ref": "defesa_producao", "escopo": ["02"], "data": jan("2027-01-27", "2027-01-27", "08:00", "15:50"),
                "descricao_literal": "Prova de Defesa de Produção Intelectual, candidatos 09 a 15"}]
        m = rodar_msgs(evs, self.H28, dt.date(2026, 12, 27), vagas=["02"])["02"]  # 30 dias antes da defesa de 27/01
        self.assertIn("26/01/2027 (terça)", m)
        self.assertIn("28/01/2027 (quinta)", m)  # a 31 dias: só entra por ser outro dia da mesma etapa

    # Grupo 8: o que o documento não diz, ou diz de forma incoerente
    def test_prova_sem_hora_diz_que_o_documento_nao_informa(self):  # UNILAB 15, área 03, conferência de 28/12/2026
        evs = [{"tipo_evento": "prova", "etapa_ref": "escrita", "data": fx("2027-01-12"),
                "descricao_literal": "Prova Escrita e Sorteio de Pontos da Prova Didática"}]
        ls = rodar(evs, self.H28, dt.date(2026, 12, 27))  # 15 dias antes
        self.assertEqual(ls, ["12/01/2027 (terça): Prova Escrita e Sorteio de Pontos da Prova Didática (o documento não informa o horário; "
                              "confira com a instituição) (faltam 15 dias)"])

    def test_prova_sem_hora_com_portoes_no_mesmo_dia_fica_sem_a_nota(self):  # IFMG 1077: os portões dão a hora
        evs = [{"tipo_evento": "prova", "etapa_ref": "objetiva", "data": fx("2027-01-12"), "descricao_literal": "Realização das Provas"},
               {"tipo_evento": "outro", "etapa_ref": "objetiva", "data": fx("2027-01-12", "07:45"),
                "descricao_literal": "Fechamento dos portões às 07h45"}]
        self.assertFalse(any("não informa o horário" in l for l in rodar(evs, self.H28, dt.date(2026, 12, 27))))

    def test_evento_com_conflito_interno_manda_confirmar(self):  # UFVJM 101, área 101.2, conferência de 28/12/2026
        evs = [{"tipo_evento": "entrega_documento", "etapa_ref": "titulos", "data": fx("2027-01-12", "08:15"),
                "descricao_literal": "Entrega dos documentos para prova de títulos na sessão pública de abertura da prova didática"}]
        m = rodar_msgs(evs, self.H28, dt.date(2026, 12, 27), extra={"conflitos_internos": [
            {"campo": "eventos[0].data", "descricao": "o cronograma põe a entrega na sessão de abertura, mas em outro dia"}]})[None]
        self.assertIn("(atenção: os documentos do concurso se contradizem nesta data; confirme com a instituição)", m)
        self.assertNotIn("o cronograma põe a entrega", m)  # a nota técnica do extrator não vai ao aluno


class Conferencia3012(unittest.TestCase):
    """Conferência de 30/12/2026, UFVJM 101, área 101.2: o resultado da prova escrita, com evento próprio, saiu sem o prazo
    de recurso, porque a regra do edital vale para qualquer resultado e a âncora dela não cita a etapa."""
    QUA, TER = dt.date(2026, 12, 30), dt.date(2026, 12, 29)
    DOC = "documentos/t/Resultado e Espelho da Prova Escrita.pdf"
    GERAL = {"tipo_evento": "recurso", "descricao_literal": "Recurso contra os resultados das provas", "fonte": {"item": "13.3"},
             "data": {"forma": "relativa", "quantidade": 2, "unidade": "dias_uteis", "sentido": "apos",
                      "evento_ancora": "publicação do ato ou do resultado recorrido (resultado)"}}

    def msg(self, extras=(), literal="Resultado e Espelho da Prova Escrita", **res):
        evs = [dict({"tipo_evento": "resultado", "etapa_ref": "escrita", "descricao_literal": literal,
                     "data": fx("2026-12-28"), "fonte": {"documento": self.DOC}}, **res)] + list(extras)
        tri = [{"caminho": self.DOC, "sha256": "s", "tipo": "resultado_etapa", "pertence": {"valor": "sim"},
                "data_publicacao": {"valor": "2026-12-28"}, "escopo": {"valor": "geral"}}]
        return rodar_msgs(evs, self.QUA, self.TER, triagem=tri)[None]

    def test_regra_geral_de_recurso_vai_com_o_resultado(self):
        ls = linhas(self.msg([self.GERAL]))
        self.assertTrue(ls[0].startswith("• Saiu o resultado de uma etapa: Resultado e Espelho"), ls)
        self.assertIn("Prazo de recurso: 2 dias úteis a contar da publicação deste resultado, em 28/12/2026 (segunda), pelo item 13.3", ls[1])

    def test_regra_da_etapa_prevalece_e_a_de_outra_etapa_nao_entra(self):
        da_etapa = dict(self.GERAL, etapa_ref="escrita", fonte={"item": "9.9"},
                        data=dict(self.GERAL["data"], quantidade=1, evento_ancora="resultado (escrita)"))
        de_outra = dict(self.GERAL, etapa_ref="didatica", fonte={"item": "10.9"})
        m = self.msg([self.GERAL, da_etapa, de_outra])
        self.assertIn("Prazo de recurso: 1 dia útil a contar", m)
        self.assertNotIn("13.3", m)
        self.assertNotIn("10.9", m)

    def test_nao_repete_quando_o_resultado_ja_fala_do_recurso_nem_no_definitivo(self):
        self.assertNotIn("Prazo de recurso", self.msg([self.GERAL], literal="Resultado da Prova Escrita; cabe recurso em 2 dias úteis (13.3)"))
        self.assertNotIn("Prazo de recurso", self.msg([self.GERAL], literal="Resultado da Prova Escrita após recursos"))
        self.assertNotIn("Prazo de recurso", self.msg([self.GERAL], fase="final"))

    def test_recurso_de_cota_nao_entra(self):
        cota = dict(self.GERAL, descricao_literal="Recurso contra o resultado da heteroidentificação dos candidatos negros",
                    data=dict(self.GERAL["data"], evento_ancora="divulgação do resultado (procedimento_cotas, resultado)"))
        self.assertNotIn("Prazo de recurso", self.msg([cota]))
