#!/usr/bin/env python3
"""Leitor de eventos dos alertas do Radar (ferramenta 2 da plataforma Aula Nota 10).

Lê as extrações e o registro do vigia num clone do aulanota10/vigia-documentos,
compara com o estado da execução anterior e produz, para um dia:

  estado.json          estado para a próxima execução (sem dado pessoal)
  agenda.json          todas as datas vigentes, normalizadas
  fila-AAAA-MM-DD.md   mensagens prontas por concurso e área, para o Samuel aprovar
  relatorio-AAAA-MM-DD.md  vigilância da cadeia vigia, extração, alerta

Regra central: uma data só vira alerta de "documento novo" quando a fonte dela é
um documento que não estava triado na execução anterior. Data que mudou num
documento já conhecido é correção do extrator e vai só ao relatório.

Uso:
  python3 agenda.py --vigia ../vigia-documentos --hoje 2026-10-05 \
      --anterior estado/estado.json --saida saida/
Sem --anterior, a execução é a linha de base: não há alerta de documento novo.
"""
import argparse, collections, datetime as dt, glob, json, os, re, unicodedata

# ---------------------------------------------------------------- regras

# alerta agendado: tipo_evento -> [(marco, [dias de antecedência])]
REGRAS = {
    # antecedência longa (pedido do Samuel em 05/10): o candidato não pode ser pego de surpresa.
    # Datas que só aparecem perto do evento chegam pelo aviso de documento novo, que é o mais cedo possível.
    # Teste com usuários virtuais de 16/12/2026: sem lembrete no último dia, quatro de oito perderam a confiança
    # ("a página diz que termina hoje e o aviso não"). Inscrição, isenção e pagamento ganham o aviso do próprio dia.
    "inscricao": [("ini", [0]), ("fim", [7, 2, 0])],
    "isencao_pedido": [("fim", [5, 2, 0])],
    "pagamento": [("fim", [2, 0])],
    # Decisão do Samuel em 22/10/2026 (ponto 2 do checklist de lançamento): resultado e homologação de inscrições
    # têm um aviso só, dois dias antes. A simulação da candidata de Letras no IFMG 1077 recebia dois por publicação
    # (dois dias antes e no dia), e o resultado não pede nada ao candidato além de ir olhar; o prazo de recurso já tem
    # aviso próprio (regra "recurso"). Critério dele: o menor número possível de mensagens. Quem tem o resultado de
    # manhã ou no sábado já só recebia este aviso, porque o do dia não saía.
    "homologacao_inscricoes": [("ini", [2])],
    "portaria_banca": [("ini", [2, 0])],
    "sorteio_tema": [("ini", [7, 1])],
    "prova": [("ini", [30, 15, 7, 2])],
    "entrega_documento": [("fim", [15, 7, 3])],
    "resultado": [("ini", [2])],  # um aviso só, ver homologacao_inscricoes
    "recurso_resultado": [("ini", [0])],
    "resultado_final": [("ini", [0])],
    "homologacao_resultado": [("ini", [0])],  # só se o concurso não tem resultado_final datado
    "convocacao": [("ini", [2, 0])],
    "recurso": [("ini", [0]), ("fim", [1])],  # só fixa ou janela; quase todos são relativos
    # "outro" guarda compromissos que o esquema não tipa (instalação da banca, restituição da taxa);
    # a conferência de 11/10 achou dois que eliminariam ou fariam perder prazo. Aviso único, 2 dias antes.
    "outro": [("ini", [2])],
    "procedimento_cotas": [("ini", [2, 0])],
    "impugnacao_banca": [("fim", [1])],
    # Sorteio da ordem ou da turma: em vários editais quem falta é eliminado, e ele vem minutos antes
    # do evento que já tinha aviso (UESC 050, UFU 118, UFTM 28, UFRPE 21; amostra de 12/10).
    "sorteio_ordem": [("ini", [7, 1])],
    "sorteio_turma": [("ini", [7, 1])],
}

# Compromisso de tipo "outro" que exige presença (instalação, abertura, portões): avisa como prova,
# e não só dois dias antes (UFBA 06, UNILA 240; amostra de 12/10).
# Conferência de 13/10: "Sessão pública para abertura do concurso" (UFBA 06, áreas 08, 11 e 37; a ausência
# elimina pelo item 8.3.2) não casava com "sessão de abertura" e ficava com o aviso único de 2 dias.
PRESENCA = re.compile(r"port[õoã]|instala[çc][ãa]o|sess[ãa]o de abertura|abertura dos trabalhos|presen[çc]a|comparec|apresentar-se|identifica[çc][ãa]o dos candidat"
                      r"|abertura do concurso|sess[ãa]o p[úu]blica[^.;]{0,60}abertura|confinamento|obrigat[óo]ri|\belimina(?!t[óo]ri)", re.I)
REGRA_PRESENCA = [("ini", [7, 2, 1])]

# Conferência de 13/10: a mensagem do dia levava um sorteio ou uma prova e deixava de fora, no mesmo
# intervalo, a sessão de abertura (UFBA 06), a prova didática sem hora (UESC 050), a didática entre a
# escrita e o projeto (UFV 47), a entrega de títulos da véspera (UFU 118) e a Turma 02 (UFTM 28), porque
# cada evento só entra no dia do próprio gatilho. Agora, toda mensagem com datas agendadas leva também os
# eventos críticos do mesmo destinatário entre hoje e a última data dela: presença, eliminação, prova,
# sorteio e entrega de documento. E leva os prazos que terminam hoje ou amanhã (IFMG 1077: a abertura das
# inscrições saía sem a isenção que acabava no dia seguinte).
CRITICOS = {"prova", "sorteio_tema", "sorteio_ordem", "sorteio_turma", "entrega_documento", "confinamento"}
# "etapa eliminatória" não é presença; e "preliminar" contém "elimina" (defeito anotado em 22/10/2026, corrigido na
# conferência de 01/11/2026, quando o complemento dos dias seguintes passou a levar resultado preliminar como compromisso)
ELIMINA = re.compile(r"\belimina(?!t[óo]ri)|obrigat[óo]ri|presen[çc]a", re.I)
DIAS_PRAZO_PROXIMO = 1
DIAS_SEQUENCIA = 7  # compromisso a até 7 dias leva os críticos dos DIAS_ANTES dias seguintes (ver completar)
# "Comparecimento obrigatório 30 minutos antes da leitura da prova escrita" (UERJ, item 11.2; conferência de 01/11/2026)
ANTES_DE = re.compile(r"\b\d+\s*(?:[(\[][^)\]]*[)\]]\s*)?minutos?\s+antes\s+d", re.I)
# A rotina "Alertas do Radar, ensaio diário" roda de domingo a sexta: sábado (weekday 5) não tem rodada.
# A fila do envio aos alunos (fila_envio.py) roda todos os dias desde 10/12/2026, mas a regra da véspera não mudou:
# o compromisso de sábado continua avisado na sexta, porque o aviso do dia sairia às 14h, depois do compromisso.
SEM_RODADA = {5}
# sessão sem o candidato (UFRGS 08: "Sessão de Avaliação do Exame de Títulos e Trabalhos, sessão não pública")
SEM_CANDIDATO = re.compile(r"n[ãa]o p[úu]blica|sem (a )?(necessidade d[ae] )?presen[çc]a|presen[çc]a apenas d|presen[çc]a n[ãa]o obrigat|de presen[çc]a n[ãa]o obrigat|presen[çc]a facultativa", re.I)
# Sessão fechada ao candidato (UFRGS 09, conferência de 27/10/2026: "Sessão de Avaliação do Exame de Títulos e
# Trabalhos, sessão não pública" entrava na lista de datas do documento novo). Só "não pública": a sessão de
# resultado "de presença não obrigatória" interessa ao candidato e continua.
NAO_PUBLICA = re.compile(r"n[ãa]o p[úu]blica", re.I)
# Prova da mesma etapa em mais de um dia (UNILA 204: didática em 20/10 à tarde e 21/10 de manhã): o aviso
# de um dia leva os outros dias seguintes, até DIAS_ANTES depois.

# Decisão do Samuel em 22/10/2026 (ponto 1 do checklist de lançamento). A simulação da candidata de Letras no
# IFMG 1077 mostrou dez avisos que ela não precisava: nove sobre heteroidentificação e avaliação de pessoa com
# deficiência, que só interessam a quem concorre por cota, e um sobre a avaliação recursal, etapa interna da
# comissão. Os de cota não somem, porque o cotista pode perder prazo eliminatório: viram "só cota" e vão só a
# quem marcou cota no cadastro. O da comissão não vai a ninguém.
# É "só cota" o evento que o extrator tipou como procedimento de cotas e o recurso ou resultado de recurso
# sobre heteroidentificação. O texto só decide quando o tipo é recurso, resultado de recurso ou "outro", e nunca
# quando a descrição mistura outra etapa (UNEB 085: "Apresentação de Memorial e da Heteroidentificação";
# IFMT 03: "pontuação das provas objetivas após a banca de heteroidentificação"; UFMS 137: lista de inscrições),
# porque aí o aviso interessa a todos.
TIPOS_COTA_PELO_TEXTO = {"recurso", "recurso_resultado", "outro"}
# Conferência de 15/11/2026 (UFRGS 09, área 07): o acesso obrigatório 5 minutos antes do "Procedimento de Análise
# Documental para Caracterização da Deficiência" (tipo "outro") ia a quem não marcou cota.
# Conferência de 01/12/2026 (IFSULDEMINAS 188): o título "Caracterização de Deficiência, 188 2026, Recursal" diz
# "de", não "da", e o aviso do documento ia a quem não marcou cota.
COTA_TEXTO = re.compile(r"autodeclara[çc][ãa]o|heteroidentifica|equipe multidisciplinar|biopsicossocial"
                        r"|caracteriza[çc][ãa]o d[ae] defici[êe]ncia"
                        # UFERSA 030, conferência de 22/12/2026: "Procedimento de Confirmação Complementar" (à autodeclaração)
                        r"|confirma[çc][ãa]o complementar", re.I)
COTA_MISTO = re.compile(r"memorial|prova|t[íi]tulo|did[áa]tica|inscri|pontua|homologa", re.I)
# Conferência de 12/11/2026 (IFSULDEMINAS 188): "candidatos inscritos nas vagas para Pessoas Pretas ou Pardas" e
# "pelo sistema de inscrição" não misturam outra etapa; só dizem quem recorre e por onde. Saem antes do teste.
# Conferência de 28/12/2026 (UFMS 137): "análise das inscrições na condição de PcD" também só diz quem recorre; o
# recurso do resultado da heteroidentificação e da análise de PcD ia a quem não marcou cota.
COTA_NAO_MISTO = re.compile(r"inscrit[oa]s?\s+(?:nas|para\s+as|às)\s+vagas|sistema\s+de\s+inscri[çc][ãa]o"
                            r"|inscri[çc](?:[õo]es|[ãa]o)\s+na\s+condi[çc][ãa]o\s+de", re.I)
# Seção 19/24 (10/12/2026). IFMG 1077: "Publicação da lista referente às inscrições nas modalidades de reserva de vagas
# (deferimento parcial ou indeferimento do pedido de reserva)" e o recurso contra ela iam a todos, porque o texto não
# fala de heteroidentificação nem de autodeclaração e porque "inscrições" contava como mistura. O mesmo padrão aparece
# nas listas de inscritos das vagas reservadas (IFMT 03, UFSCar 004, UNCISAL 01), no prazo para desistir da reserva
# (UNILAB 14 e 15, UFSJ), no laudo para concorrer à vaga de pessoa com deficiência (IFG 02, UFMA 400) e no recurso de
# quem se declarou cotista por engano (UFRA 10, UFRN 058). O texto cujo assunto é a própria reserva de vagas também é
# "só cota", com os tipos de TIPOS_COTA_PELO_TEXTO e a homologação de inscrições. "Cota" sozinha não basta: a cota de
# hipossuficiência econômica da UERJ não é modalidade do perfil e continua indo a todos.
COTA_RESERVA = re.compile(r"reserva\s+de\s+vagas?|vagas?\s+reservad|\bcotistas?\b|condi[çc][ãa]o\s+de\s+cotas?"
                          r"|\bcotas?\s+(?:[ée]tnic|racia|para\s+pessoas|de\s+negr|ind[íi]gen|quilombol|\(?PP)", re.I)
# O que liga a inscrição à reserva, o momento contado da inscrição e o "concorre só pela ampla concorrência" não
# misturam outra etapa: dizem quem, quando e o que acontece sem o documento.
RESERVA_NAO_MISTO = re.compile(
    r"inscri[çc](?:[õo]es|[ãa]o)\s+(?:deferidas?\s+)?(?:nas\s+modalidades|para\s+(?:concorrer\s+)?[àa]s?\s+vagas?)"
    r"|(?:no\s+)?ato\s+da\s+inscri[çc][ãa]o"
    r"|(?:e-mail|sistema|formul[áa]rio|p[áa]gina|link)\b[^.;:]{0,50}?\binscri[çc](?:[ãa]o|[õo]es)"
    r"|(?:[úu]ltimo\s+dia|encerramento|t[ée]rmino|fim)\s+d[oa]s?\s+(?:per[íi]odo\s+de\s+)?inscri[çc](?:[ãa]o|[õo]es)"
    r"|(?:as\s+)?inscri[çc][õo]es\s+se\s+encerram"
    r"|concorre(?:r[áa])?\s+(?:s[óo]|somente|apenas)\s+(?:pel[ao]s?|n[ao]s?|[àa]s?)\s+(?:vagas?\s+d[ae]\s+)?ampla\s+concorr[êe]ncia"
    r"|aprovad[oa]s?\s+n[ao]\s+(?:prova|etapa)\s+\w+"
    r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.I)  # endereço de e-mail (UNILAB: inscricoesics@unilab.edu.br)
# Na reserva, misturam também o atendimento especial, a ampla concorrência e a distribuição das vagas entre as áreas
# (UNEB 085, UFRPE 21, IFMT 03 ev-0094, UFCA 63, UFTM 28, UFSCar ev-0017): essas datas valem para todos.
RESERVA_MISTO = re.compile(r"atendimento|ampla\s+concorr|distribui|sorteio|quadro\s+de\s+vagas|lota[çc]|contemplad", re.I)
TIPOS_COTA_RESERVA = TIPOS_COTA_PELO_TEXTO | {"homologacao_inscricoes"}
INTERNO_DA_COMISSAO = re.compile(r"^\W*(?:\(per[ií]odo para\)\s*)?avalia[çc][ãa]o recursal\b", re.I)


def itens_doc_por_area(quais, dests, fora=()):
    """Para o aviso de documento novo: devolve (destino, evento do documento que vale para ele) por destino.

    Conferência de 29/10/2026. URCA 02: o resultado da escrita traz um sorteio por setor, e o aviso de cada área
    tem de citar o do próprio setor, não o primeiro do documento. UNILA 204: os resultados das bancas de cotas
    só valem para as áreas 02 e 03; quando todos os eventos do documento têm escopo de área, o aviso vai só
    a essas áreas, e não às outras nem ao destino geral. Sem evento, o aviso vai a todos os destinos, sem rótulo."""
    if not quais:
        return [(d, None) for d in dests]
    geral = [e for e in quais if e.get("escopo") == "geral"]
    out = []
    for d in dests:
        if d is None:
            if geral:
                out.append((d, geral[0]))
            else:
                # destino geral ("todas as áreas"): o aviso se abre nas áreas que o documento cita, cada uma com o seu evento
                areas = sorted({a for e in quais for a in e.get("escopo") or []} - set(x for x in dests if x) - set(fora))
                out.extend((a, next(e for e in quais if a in e.get("escopo"))) for a in areas)
            continue
        proprio = [e for e in quais if e.get("escopo") != "geral" and d in e.get("escopo")]
        q = (proprio or geral or [None])[0]
        if q is not None:
            out.append((d, q))
    return out


def so_cota(e):
    """O aviso deste evento interessa só a quem concorre por cota."""
    lit = e.get("descricao_literal") or ""
    if e.get("tipo_evento") == "procedimento_cotas":
        return True
    t = e.get("tipo_evento")
    # Conferência de 21/12/2026, UFERSA 030: o recurso contra o resultado do procedimento de cotas ("análise do fenótipo",
    # "avaliação presencial da deficiência") é só de cotista, ainda que o texto não fale em cota
    ref = ancora_de((e.get("data") or {}).get("evento_ancora")) if (e.get("data") or {}).get("forma") == "relativa" else None
    if e.get("_ancora_cota") or (t == "recurso" and ref and ref[1] == "procedimento_cotas"):
        return True
    if t in TIPOS_COTA_PELO_TEXTO and COTA_TEXTO.search(lit) and not COTA_MISTO.search(COTA_NAO_MISTO.sub(" ", lit)):
        return True
    return t in TIPOS_COTA_RESERVA and texto_da_reserva(lit)


def texto_da_reserva(texto):
    """O assunto do texto é a própria reserva de vagas (lista de inscritos nela, pedido, desistência, documento para
    concorrer a ela), sem outra etapa nem o atendimento especial (seção 19/24, IFMG 1077)."""
    t = texto or ""
    if not COTA_RESERVA.search(t):
        return False
    resto = RESERVA_NAO_MISTO.sub(" ", COTA_NAO_MISTO.sub(" ", t))
    return not COTA_MISTO.search(resto) and not RESERVA_MISTO.search(resto)


def titulo_so_cota(titulo):
    """Documento que, pelo título, só trata de procedimento de cota (IFSULDEMINAS 188, conferência de 17/11/2026:
    "Heteroidentificação - Edital 188_2026 - Final" e "- Recursos" iam a todos, porque a data já estava no estado
    por outro documento e o próprio documento não tinha evento para o teste de so_cota) ou da reserva de vagas."""
    t = titulo or ""
    return bool(COTA_TEXTO.search(t)) and not COTA_MISTO.search(COTA_NAO_MISTO.sub(" ", t)) or texto_da_reserva(t)


def interno_da_comissao(e):
    """Etapa interna da comissão, sem ação do candidato (IFMG 1077: "Avaliação recursal"): não vira aviso."""
    return e.get("tipo_evento") == "outro" and bool(INTERNO_DA_COMISSAO.search(e.get("descricao_literal") or ""))


# Pedido do Samuel em 10/12/2026 (seção 16/23): a cota tem modalidade, porque a heteroidentificação e a avaliação
# da deficiência têm datas diferentes. O aviso "só cota" vai a quem marcou a modalidade que o texto dele cita; o que
# não cita nenhuma ("procedimento de confirmação complementar à autodeclaração", "verificação documental") vai a
# todos os cotistas, para ninguém perder prazo eliminatório. Siglas de edital: PP/PPP/PN (pretos e pardos, pessoas
# negras), PI (indígenas), PQ (quilombolas), PPI e PPIQ (os três grupos). "Autodeclaração" é o procedimento dos três
# grupos (a pessoa com deficiência comprova por laudo e avaliação), então o texto que fala dela vale para os três:
# no IFMG 1077, "procedimentos complementares à Autodeclaração (PN, PI, PQ) e Avaliação de Equipe Multidisciplinar
# (PcD)" ia só a indígenas, quilombolas e PcD, porque "PN" não era reconhecido.
AUTODECLARACAO = r"|autodeclara"
MODALIDADES_COTA = {
    "negros": re.compile(r"heteroidentifica|pret[oa]s|pard[oa]s|negr[oa]s|fenot[íi]p|[ée]tnico-racia|racia(?:l|is)\b"
                         r"|\bPPP?\b|\bPN\b|\bPPIQ?\b" + AUTODECLARACAO, re.I),
    "indigenas": re.compile(r"ind[íi]gen|\bPI\b|\bPPIQ?\b" + AUTODECLARACAO, re.I),
    "quilombolas": re.compile(r"quilombol|\bPQ\b|\bPPIQ\b" + AUTODECLARACAO, re.I),
    "pcd": re.compile(r"defici[êe]ncia|\bpcd\b|equipe multi(?:disciplinar|profissional)|biopsicossocial|laudo|per[íi]cia", re.I),
}


def modalidades_cota(texto):
    """Modalidades de cota que o texto cita; vazio quando não cita nenhuma (vale para todos os cotistas)."""
    return sorted(m for m, r in MODALIDADES_COTA.items() if r.search(texto or ""))


def itens_do_publico(itens, cota):
    """Itens que o destinatário recebe. cota=True: todos (quem marcou cota sem dizer a modalidade); cota falso: sem
    os "só cota"; cota como lista de modalidades: os "só cota" que citam uma delas ou que não citam nenhuma."""
    if cota is True:
        return list(itens)
    if not cota:
        return [x for x in itens if not x.get("so_cota")]
    minhas = set(cota)
    out = []
    for x in itens:
        if x.get("so_cota"):
            m = modalidades_cota(x.get("texto"))
            if m and not minhas & set(m):
                continue
        out.append(x)
    return out


def publico_do_perfil(perfil):
    """O público do aluno: a lista de modalidades ("cotas") se o cadastro a traz; senão o campo "cota" (verdadeiro se
    concorre por cota, sem dizer a modalidade; nos perfis de ensaio, perfis-ensaio.json)."""
    p = perfil or {}
    if p.get("cotas"):
        return sorted(p["cotas"])
    return bool(p.get("cota"))

# Etapas em que cada candidato se apresenta sozinho: numa janela de um dia, "das 09:30 às 16:30" junta os
# horários de vários candidatos (UFRGS 08, área 12: 16:30 é o início do quinto, não o fim da sessão).
INDIVIDUAIS = {"didatica", "defesa_producao", "memorial", "projeto", "entrevista"}

# Instituições fora do horário de Brasília (IFMT 03: o edital diz que vale o horário de Cuiabá).
# A extração ainda não tem o horário de referência do edital; o leitor só lembra o candidato de conferir.
FUSO_UF = {"MT": "Mato Grosso", "MS": "Mato Grosso do Sul", "RO": "Rondônia", "RR": "Roraima",
           "AM": "Amazonas", "AC": "Acre"}
FUSO_DIF = {"MT": "uma hora a menos", "MS": "uma hora a menos", "RO": "uma hora a menos", "RR": "uma hora a menos",
            "AM": "uma hora a menos", "AC": "duas horas a menos"}
FUSO_SIGLA = {"IFMT": "MT", "UFMT": "MT", "UNEMAT": "MT", "UFR": "MT", "IFMS": "MS", "UFMS": "MS", "UEMS": "MS",
              "UFGD": "MS", "IFRO": "RO", "UNIR": "RO", "IFRR": "RR", "UFRR": "RR", "UERR": "RR", "IFAM": "AM",
              "UFAM": "AM", "UEA": "AM", "IFAC": "AC", "UFAC": "AC"}

# Simulação de 12/10 (filas de 13/10 a 02/11, 150 linhas conferidas): o aviso da prova saía 30 e 15 dias antes
# sem o sorteio, a abertura ou a chegada obrigatória que vêm antes dela, e que só tinham aviso a 7 dias
# (UERJ, UFU 118, UNILAB 14, UFBA 06, IFMG 607). Todo aviso de compromisso leva junto esses eventos.
COMPROMISSOS = {"prova", "sorteio_tema", "convocacao", "entrega_documento"}
TIPOS_ANTES = {"sorteio_ordem", "sorteio_turma", "sorteio_tema", "convocacao"}
DIAS_ANTES = 3

# Prazos: uma data fixa num deles é o último dia, e a hora é limite ("até 16:00"), não horário de
# início (FMUSP 168, UFRJ 942; amostra de 12/10). Entrega com hora marcada é compromisso, não prazo.
PRAZOS = {"inscricao", "isencao_pedido", "pagamento", "entrega_documento", "recurso",
          "impugnacao_edital", "impugnacao_banca"}

# Retificação que muda um evento só para parte das áreas (regra 10 de extracoes/_regras/datas-e-presenca.md,
# decisão do Samuel de 12/10/2026): o evento geral continua vigente e entra um evento do mesmo tipo, etapa
# e fase com escopo só das áreas atingidas. Para essas áreas vale o de escopo mais estreito, e o geral não
# chega a elas (UFVJM 101: isenção geral até 13/10, seis áreas até 27/10). Só nestes tipos há um evento
# por área; sorteio, entrega, recurso e presença podem ter vários e não entram.
SUBSTITUIVEIS = {"inscricao", "isencao_pedido", "pagamento", "homologacao_inscricoes", "resultado_final", "prova"}

# Tipos de evento que acontecem num dia só. Uma janela longa num deles é "período provável"
# (UFSM 221: provas "de 08/11/2026 a 21/02/2027"), não a data do evento: não vira alerta agendado
# com data, com uma exceção, a prova. Quando o edital dá só o período da prova (IFMG 1077: didática
# de 19 a 29/04/2027), o candidato precisa saber que ele começa, e a simulação de 12/10 mostrou a
# candidata sem nenhum aviso entre a convocação e o resultado. O aviso diz que é o período, e não
# a data dela, e sai 30, 15 e 7 dias antes do início do período (sem o aviso de 2 dias, que
# valeria para uma data marcada). Companheiro sem data (sorteio condicionado) não vai junto.
PONTUAIS = {"prova", "sorteio_tema", "convocacao", "resultado", "resultado_final", "homologacao_inscricoes",
            "homologacao_resultado", "portaria_banca", "recurso_resultado", "isencao_resultado",
            "sorteio_ordem", "sorteio_turma"}
JANELA_LONGA = 7  # dias
REGRA_PERIODO = [("ini", [30, 15, 7])]
AVISO_PERIODO = "O edital informa só o período, e não a data da sua prova: a data de cada candidato é divulgada depois pela instituição."

# documento novo que vale aviso mesmo sem data (tipo da triagem)
DOC_AVISO = {
    "portaria_banca": "a composição da banca",
    "retificacao_portaria_banca": "uma retificação da banca",
    "convocacao": "uma convocação",
    "homologados_preliminar": "a lista preliminar de inscrições homologadas",
    "homologados_final": "a lista final de inscrições homologadas",
    "resultado_etapa": "o resultado de uma etapa",
    "resultado_final": "o resultado final",
    "resultado_recursos": "o resultado dos recursos",
    "homologacao_resultado": "a homologação do resultado",
    "programa_da_area": "o programa da área",
    "sorteio": "o resultado de um sorteio",
    "retificacao": "uma retificação do edital",
    "retificacao_cronograma": "uma retificação do cronograma",
    "cronograma": "o cronograma",
    "isencao_resultado": "o resultado dos pedidos de isenção",
    "prorrogacao": "uma prorrogação de prazo",
    "reabertura_inscricoes": "a reabertura das inscrições",
    "edital_por_escopo": "um edital específico",
    "suspensao": "a suspensão do concurso",
    "retomada": "a retomada do concurso",
    "impugnacao_banca_resultado": "o resultado das impugnações da banca",
    "sorteio_reserva_resultado": "o resultado do sorteio da reserva de vagas",
}

# pendência diferida resolvida: prefixo do campo -> o que saiu
PEND_FRASE = [
    ("bancas", "a composição da banca"),
    ("inscritos_homologados", "a lista de inscritos homologados"),
    ("homologados", "a lista de inscritos homologados"),
    ("didatica.padrao.temas", "a lista de temas da prova didática"),
    ("titulos.padrao.entrega", "a forma de entrega dos títulos"),
    ("didatica.padrao.plano_de_aula", "a forma de entrega do plano de aula"),
]

NOME_EVENTO = {
    "inscricao": "inscrições", "isencao_pedido": "pedido de isenção da taxa",
    "pagamento": "pagamento da taxa de inscrição",
    "homologacao_inscricoes": "homologação das inscrições", "isencao_resultado": "resultado da isenção",
    "portaria_banca": "divulgação da banca", "sorteio_tema": "sorteio do tema",
    "prova": "prova", "entrega_documento": "entrega de documentos",
    "resultado": "resultado", "recurso_resultado": "resultado dos recursos",
    "resultado_final": "resultado final", "homologacao_resultado": "homologação do resultado",
    "convocacao": "convocação", "recurso": "prazo de recurso",
    "sorteio_ordem": "sorteio da ordem de apresentação", "sorteio_turma": "sorteio das turmas",
    # tipos que antes caíam no nome interno ("Outro", "Procedimento cotas", "Impugnacao edital")
    "publicacao_edital": "publicação do edital", "procedimento_cotas": "procedimento de cotas",
    "impugnacao_edital": "impugnação ao edital", "impugnacao_edital_resultado": "resultado da impugnação ao edital",
    "impugnacao_banca": "impugnação da banca", "impugnacao_banca_resultado": "resultado da impugnação da banca",
    "atendimento_especial_resultado": "resultado do atendimento especial", "sorteio_reserva": "sorteio da reserva de vagas",
    "suspensao": "suspensão do concurso", "retomada": "retomada do concurso", "cancelamento": "cancelamento do concurso",
    "confinamento": "confinamento", "outro": "outra data do cronograma",
}
NOME_ETAPA = {"defesa_producao": "defesa da produção intelectual", "didatica": "prova didática", "escrita": "prova escrita", "objetiva": "prova objetiva",
              "titulos": "prova de títulos", "memorial": "defesa de memorial", "projeto": "projeto",
              "pratica": "prova prática", "entrevista": "entrevista"}
DOC_IMPORTANTE_VIGIA = {"convocacao", "banca", "resultado", "retificacao", "cronograma",
                        "homologacao_inscricoes", "edital_complementar"}

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def caminho_resolucao(p):
    """Caminho do documento que resolveu a pendência. O esquema grava resolvida_em como {caminho, data},
    mas algumas extrações gravaram só o texto: o caminho do documento ou só a data (rodada de 10/11/2026,
    UFERSA 030, UFC 48, UERJ 228 e 255, UNIMONTES 12 e 16). Texto que é caminho vale como caminho; data, não."""
    r = p.get("resolvida_em")
    if isinstance(r, dict):
        return r.get("caminho")
    if isinstance(r, str) and r.startswith("documentos/"):
        return r
    return None


def D(s):
    try:
        return dt.date.fromisoformat(s[:10]) if s else None
    except (TypeError, ValueError):
        return None


def fmt(d):
    return f"{d.day:02d}/{d.month:02d}/{d.year} ({DIAS[d.weekday()]})"


def falta(d, hoje):
    n = (d - hoje).days
    return "é hoje" if n == 0 else "é amanhã" if n == 1 else f"faltam {n} dias" if n > 1 else f"foi há {-n} dias"


def val(x):
    return x.get("valor") if isinstance(x, dict) else x


def intervalo(data):
    """(forma, inicio, fim, hora) de um campo data do esquema v2."""
    if not isinstance(data, dict):
        return None, None, None, None
    f = data.get("forma")
    if f == "fixa":
        d = D(data.get("data"))
        return f, d, d, data.get("hora")
    if f == "janela":
        i, j = data.get("inicio") or {}, data.get("fim") or {}
        return f, D(i.get("data")), D(j.get("data")), i.get("hora") or j.get("hora")
    return f, None, None, None


UNIDADE = {"dias_uteis": "dias úteis", "dias_corridos": "dias", "dias": "dias", "horas": "horas",
           "dia_util": "dia útil", "dia": "dia", "hora": "hora", "semanas": "semanas", "meses": "meses"}


def limpa_ancora(a):
    """evento_ancora pode trazer a referência interna entre parênteses: '... (procedimento_cotas, resultado)'."""
    if isinstance(a, dict):
        a = a.get("descricao") or a.get("literal") or a.get("tipo_evento") or ""
    a = re.sub(r"\s*\([a-z_]+(?:,\s*[a-z_]+)*\)", "", str(a or ""))
    return a.replace("_", " ").strip() or "o evento de referência"


def prazo_fixo(tipo, data):
    """Data fixa que é o último dia de um prazo (e não um compromisso com hora marcada). A data calculada de um
    prazo relativo ("_limite", ver resolver_relativas) é limite mesmo com hora: o upload até 24 horas depois do
    resultado das 17:00 vai "até 17:00" do dia seguinte, e não "às 17:00"."""
    f, i, _, h = intervalo(data)
    return bool(f == "fixa" and i and tipo in PRAZOS and (data.get("_limite") or not (tipo == "entrega_documento" and h)))


def minutos(h):
    try:
        a, b = str(h)[:5].split(":")
        return int(a) * 60 + int(b)
    except (ValueError, TypeError):
        return None


def texto_data(data, hoje, tipo=None, etapa=None):
    """tipo é o tipo_evento: sem ele, vale o comportamento antigo (janela longa = período provável)."""
    if not isinstance(data, dict):
        return str(data) if data not in (None, "") else "não informado"
    f, i, j, h = intervalo(data)
    hora = f", às {h}" if h else ""
    if prazo_fixo(tipo, data):
        return f"até {fmt(i)}{', ' + h if h else ''}"
    if f == "fixa" and i:
        return f"{fmt(i)}{hora}"
    if f == "janela" and i and j:
        hi, hj = (data.get("inicio") or {}).get("hora"), (data.get("fim") or {}).get("hora")
        mi, mj = minutos(hi), minutos(hj)
        if i == j and tipo == "prova" and etapa in INDIVIDUAIS and mi is not None and mj is not None and mj - mi >= 120:
            # UFRGS 08, área 12: a janela junta os horários de cada candidato, não é uma sessão única
            return f"{fmt(i)}, em horários individuais entre {hi} e {hj} (confira o seu no cronograma)"
        if i == j:  # a hora não pode sumir: UFBA, entrega de 30 minutos virou "de 19/10 a 19/10"
            return (f"{fmt(i)}, às {hi}" if hi and hi == hj else  # IFMT: um só candidato, "das 19:00 às 19:00"
                    f"{fmt(i)}, das {hi} às {hj}" if hi and hj else
                    f"{fmt(i)}, a partir das {hi}" if hi else f"{fmt(i)}, até {hj}" if hj else fmt(i))
        # só evento pontual tem "período provável"; inscrição de 15 dias é prazo firme (UNILAB 14, UFRN 108)
        if (j - i).days > JANELA_LONGA and not (hi or hj) and (tipo is None or tipo in PONTUAIS):
            return f"período provável de {fmt(i)} a {fmt(j)}"
        return f"de {fmt(i)}{', às ' + hi if hi else ''} a {fmt(j)}{', até ' + hj if hj else ''}"
    if f == "janela" and (i or j):
        return f"{'a partir de ' + fmt(i) if i else 'até ' + fmt(j)}"
    if f == "relativa":
        q, u = data.get("quantidade"), data.get("unidade")
        # sem unidade, a frase não pode virar "7 depois de" (UERJ 233 e 250): diz que o edital não informa
        u = " (unidade não informada no edital)" if u in (None, "nao_informada") else f" {UNIDADE.get(u, u.replace('_', ' '))}"
        s = "depois de" if data.get("sentido") == "apos" else "antes de"
        ate = "até " if tipo in PRAZOS and data.get("sentido") == "apos" else ""  # "em até 3 dias úteis" é limite
        return f"{ate}{q}{u} {s} {limpa_ancora(data.get('evento_ancora'))}"
    if f == "condicionada":
        return data.get("condicao_literal") or "data a definir"
    return "data não informada"


def corta(t, n=180):
    """Corta em fim de oração, nunca no meio de uma palavra que mude o sentido."""
    t = re.sub(r"\s+", " ", t or "").strip().rstrip(".;:,")
    if len(t) <= n:
        return t
    # Conferência de 13/12/2026, USP RH 038: o corte caía na vírgula de dentro de "(local, data e horário a definir)"
    # e a linha saía com um parêntese aberto que não fechava. O corte por oração só vale fora de parênteses.
    m = max((k for s in ("; ", ", ", " - ", ": ") for k in posicoes(t, s, n) if fora_de_parenteses(t, k)), default=-1)
    if m > n // 2:
        return t[:m] + "..."
    # Conferência de 01/11/2026, UFPel 028: sem fim de oração na segunda metade, o corte por palavra caía no meio do
    # conflito ("a seção 2 do formulário dá ... às 08 horas e o cronograma dá a...") e escondia o horário da instalação.
    # Se a frase termina até FRASE_EXTRA caracteres depois do limite, ela vai inteira.
    fim = t.find(". ", n)
    fim = len(t) if fim < 0 and len(t) <= n + FRASE_EXTRA else fim
    if 0 <= fim <= n + FRASE_EXTRA:
        return sem_parentese_aberto(t[:fim].rstrip(".;:,"), fim < len(t))
    return sem_parentese_aberto(t[:n].rsplit(" ", 1)[0], True)


FRASE_EXTRA = 100


def posicoes(t, s, n):
    """Posições de s em t antes de n."""
    k = t.find(s)
    while 0 <= k < n:
        yield k
        k = t.find(s, k + 1)


def fora_de_parenteses(t, k):
    return t.count("(", 0, k) <= t.count(")", 0, k)


def sem_parentese_aberto(t, cortado):
    """Texto cortado dentro de um parêntese perde o parêntese inteiro, para não sair "(local" sem fechar."""
    if cortado:
        while t.count("(") > t.count(")"):
            t = t[:t.rfind("(")].rstrip(" ,;:-")
    return t + ("..." if cortado else "")


# Fragmentos de rótulo que o edital deixa soltos entre parênteses: "(período para) Realização da Prova" e
# "Resultado das solicitações ... (a partir do dia)". O texto da data já diz que é período e a partir de quando.
ROTULO_SOLTO_INI = re.compile(r"^\s*\(\s*(?:per[ií]odo|prazo|data|datas)\s+(?:para|de|do|da)\s*\)\s*", re.I)
ROTULO_SOLTO_FIM = re.compile(r"\s*\(\s*(?:a partir (?:do dia|de|da|das|do|dos)|at[ée]|no dia|em)\s*\)\s*$", re.I)


PORTOES = re.compile(r"fechamento d[oe]s? port[õoãa]", re.I)
ACESSO_FECHA = re.compile(r"acess|entrar|ingress|adentr|permitid", re.I)
VERBO_DE_TEMPO = re.compile(r"\s+(?:(?:ser[áa]|[ée]|ocorrer[áa]|acontecer[áa])\s+(?:realizad[oa]s?|feit[oa]s?|efetuad[oa]s?)|ocorrer[áa]|acontecer[áa]|ocorre|acontece)\s*$", re.I)


def resumo_dos_portoes(lit):
    """Fechamento dos portões: o que o candidato precisa é do horário e de que depois dele não se entra. O edital
    põe a regra inteira numa frase só (IFMG 1077: "...; em nenhuma hipótese as pessoas candidatas poderão acessar
    os locais de prova após o fechamento dos..."), que o corte de 180 caracteres deixava pela metade."""
    if not PORTOES.search(lit) or ";" not in lit:
        return lit
    ini, resto = lit.split(";", 1)
    return ini.strip() + ("; depois disso não se entra" if ACESSO_FECHA.search(resto) else "")


def sem_tempo_repetido(rot, quando):
    """O texto da data já abre a linha ("10 minutos antes do início de aplicação das provas: ..."). Quando o rótulo
    repete essa mesma expressão no fim ("... será realizado 10 minutos antes do início de aplicação das provas"),
    a repetição sai, com o verbo que a ligava (IFMG 1077, sorteio do tema da dissertativa)."""
    q = (quando or "").strip().rstrip(".")
    if len(q) < 15 or not rot:
        return rot
    i = rot.lower().rfind(q.lower())
    if i <= 0 or rot[i + len(q):].strip():
        return rot
    antes = VERBO_DE_TEMPO.sub("", rot[:i].rstrip()).rstrip(" ,;:")
    return antes if len(antes) >= 15 else rot


CAMPUS_ENTRE_PARENTESES = re.compile(r"\s*\((?:[A-Z]{2,}\s+)?campus\s+([^()]*)\)", re.I)


def sem_campus_de_lotacao(lit, lotacoes):
    """Conferência de 01/11/2026, IFMT 03: "Prova de Desempenho Didático, Física (IFMT Campus Confresa)" levava o
    candidato a ir a Confresa, mas o campus entre parênteses é o da lotação da vaga (a unidade da área no quadro de
    vagas), e a prova é em Cuiabá. O parêntese sai quando o campus que ele cita é a unidade das áreas do evento."""
    if not lotacoes:
        return lit
    nomes = [norma_titulo(u) for u in lotacoes if u]

    def troca(m):
        p = norma_titulo(m.group(1))
        lotacao = any(n and (p == n or p.startswith(n.split(" centro ")[0]) or n.startswith(p)) for n in nomes)
        return "" if lotacao else m.group(0)
    return CAMPUS_ENTRE_PARENTESES.sub(troca, lit)


def rotulo(e):
    """O que o candidato lê é a descrição literal do edital, e não o nome do tipo interno.
    A conferência de 11/10 mostrou que o tipo engana ("resultado final" para o resultado preliminar,
    "homologação" para a lista de inscritos, "Outro", "Impugnacao banca"), enquanto o texto literal
    traz o que importa ("horário de fechamento das salas", "previsão")."""
    lit = re.sub(r"\s*\((?:Edital\b|item\b|itens\b|faixa\b|ver\b|cf\.)[^)]*\)", "", e.get("descricao_literal") or "", flags=re.I)
    # Conferência de 13/12/2026, UFV 57 e 59: o código interno "(ev-0015)" do extrator chegava ao aluno
    lit = CODIGO_INTERNO.sub("", lit)
    lit = ROTULO_SOLTO_FIM.sub("", ROTULO_SOLTO_INI.sub("", lit)).strip()
    lit = sem_campus_de_lotacao(lit, e.get("_lotacao"))
    lit = resumo_dos_portoes(lit)
    # a marca de previsão que o extrator põe no fim do literal (regra de 12/10) não pode sumir no corte
    marca = re.search(r"\s*\((?:previs|prov[áa]vel|data prev|datas prov|data prov|cronograma previsto)[^)]*\)\s*$", lit, re.I)
    inteiro, lit = lit, corta(lit)
    sufixo = ""
    if marca and len(marca.group(0).strip()) > MARCA_LONGA and marca.group(0).strip() not in lit:
        # Conferência de 28/12/2026, UFVJM 101, áreas 101.1 e 101.2: a marca de previsão do cronograma tem 150 caracteres
        # ("cronograma previsto, que poderá ser alterado mediante...") e, para caber, a descrição era cortada em 28: "Sessão
        # de Abertura da prova...", sem dizer que é a abertura da prova didática, com presença obrigatória, e que a falta
        # elimina. A marca longa não tira espaço da descrição: a descrição é cortada no limite dela, e a marca fica só com
        # a primeira oração ("(cronograma previsto)").
        inteiro = inteiro[:marca.start()]
        lit = corta(inteiro)
        sufixo = " " + re.split(r"[,;:]", marca.group(0).strip(), maxsplit=1)[0].rstrip(" )") + ")"
        marca = None
    if ELIMINA_NO_CORTE.search(inteiro) and not ELIMINA_NO_CORTE.search(lit):
        # Conferência de 13/12/2026, UFG 22: o corte tirava "...estará eliminado do concurso" do Ato de Instalação e
        # deixava só a presença obrigatória; a consequência eliminatória não pode sumir da linha
        lit += " (sob pena de eliminação)"
    onde = ONDE_SAI_O_HORARIO.search(inteiro)
    if onde and norma_titulo(onde.group(0)) not in norma_titulo(lit):
        # Conferência de 28/12/2026, UFG 22: o sorteio do ponto da prova escrita saía só com "com a antecedência especificada
        # nas normas complementares", e o corte tirava "os horários são divulgados no ato de instalação"
        lit += f" ({onde.group(0).strip()})"
    if marca and marca.group(0).strip() not in lit:
        lit = corta(lit[: -len(marca.group(0))] if lit.endswith(marca.group(0)) else lit, 180 - len(marca.group(0))) + " " + marca.group(0).strip()
    lit += sufixo
    if len(lit) >= 8:
        return lit[0].upper() + lit[1:]
    n = nome_evento(e)
    return n[0].upper() + n[1:]


MARCA_LONGA = 60
CODIGO_INTERNO = re.compile(r"\s*\((?:ev|pd|pe)-\d{3,4}\)", re.I)
# "eliminado", "eliminação", "será eliminado", "desclassificado"; não casa com "preliminar" (ver ELIMINA)
ELIMINA_NO_CORTE = re.compile(r"\belimina(?:d[oa]s?|[çc][ãa]o)\b|\bdesclassificad[oa]s?\b", re.I)


# onde ou quando o horário é divulgado: "os horários são divulgados no ato de instalação", "local e horário divulgados no..."
ONDE_SAI_O_HORARIO = re.compile(r"(?:\bos?\s+)?(?:\blocal\s+e\s+|\blocais\s+e\s+)?\bhor[áa]rios?\s+(?:(?:s[ãa]o|ser[ãa]o|[ée]|ser[áa])\s+)?"
                                r"divulgad[oa]s?\s+[^;.()]{5,80}", re.I)


SORTEIOS = {"sorteio_tema", "sorteio_ordem", "sorteio_turma"}
# Conferência de 28/12/2026, UFVJM 101, áreas 101.1 e 101.2: "24 horas antes da realização da primeira prova didática"
# também é um sorteio só para todos, e a regra geral saía abaixo do sorteio já marcado no cronograma da área
SORTEIO_UNICO = re.compile(r"primeir[oa]s?\s+candidat|in[íi]cio\s+d[ao]s?\s+(?:prova|apresenta)"
                           r"|primeir[oa]s?\s+(?:prova|aula|apresenta)", re.I)
ANTECEDENCIA_MINIMA = re.compile(r"m[íi]nim|pelo menos|ao menos", re.I)


def sorteio_relativo_datado(c, p, eventos, d):
    """Conferência de 28/12/2026 (UFG 22, áreas 09, 25 e 26; USP RH 038). O sorteio único que o edital marca "N horas antes do
    início da prova" saía só com a regra, e o candidato tinha de fazer a conta e podia tomar a antecedência mínima por
    hora exata. Quando a prova p é a primeira da etapa para o destinatário d, devolve (dia, hora ou None, firme): firme
    quando a prova tem dia marcado (a conta dá o dia e, com a hora da prova, a hora); não firme quando a prova só tem
    o período em que vai cair (a conta dá o dia mais próximo possível). None quando a conta não é certa: sorteio por
    candidato, unidade que não se conta (dia útil), horas quebradas sem a hora da prova ou outra prova da etapa antes."""
    dd = c.get("data") or {}
    if c["tipo_evento"] not in SORTEIOS or dd.get("forma") != "relativa" or dd.get("sentido") != "antes" or p["tipo_evento"] != "prova":
        return None
    un, q = UNIDADES_CONTAVEIS.get(dd.get("unidade")), dd.get("quantidade")
    if not un or not isinstance(q, (int, float)) or q <= 0:
        return None
    if SORTEIO_POR_CANDIDATO.search(f"{c.get('descricao_literal') or ''} {limpa_ancora(dd.get('evento_ancora'))}"):
        return None
    f, i, j, h = intervalo(p["data"])
    if f not in ("fixa", "janela") or not i:
        return None
    for x in eventos:
        if x is p or x.get("estado") != "vigente" or x["tipo_evento"] != "prova" or x.get("etapa_ref") != p.get("etapa_ref"):
            continue
        xi = intervalo(x["data"])[1]
        if xi and xi < i and (x["escopo"] == "geral" or (d is not None and d in x["escopo"])):
            return None
    firme = f == "fixa" or i == j
    if un == "dia":
        return i - dt.timedelta(days=q), None, firme
    if firme and minutos(h) is not None:
        t1 = dt.datetime.combine(i, dt.time(minutos(h) // 60, minutos(h) % 60)) - dt.timedelta(hours=q)
        return t1.date(), t1.strftime("%H:%M"), True
    if q % 24:
        return None
    return i - dt.timedelta(days=q // 24), None, firme


def linha_do_sorteio_relativo(c, p, calc, hoje):
    """Texto da linha do sorteio com a data que a regra do edital dá (ver sorteio_relativo_datado)."""
    nd, nh, firme = calc
    dd = c["data"]
    minima = bool(ANTECEDENCIA_MINIMA.search(f"{c.get('descricao_literal') or ''} {dd.get('evento_ancora')}"))
    q, unid = dd["quantidade"], UNIDADE.get(dd.get("unidade"), dd.get("unidade"))
    _, pi, _, ph = intervalo(p["data"])
    rot = re.sub(r"[\s\-–—:;,]+$", "", sem_tempo_repetido(rotulo(c), texto_ev(c, hoje)))
    if not firme:
        return (f"{texto_ev(c, hoje)}: {rot} (a prova pode começar em {fmt(pi)}; nesse caso, o sorteio é "
                f"{'até ' if minima else 'em '}{fmt(nd)})")
    quando_p = fmt(pi) + (f", às {ph}" if ph else "")
    if minima:
        return (f"até {fmt(nd)}{', ' + nh if nh else ''}: {rot} (conta do edital: antecedência mínima de {q:g} {unid} "
                f"antes da prova, em {quando_p}; o sorteio pode ser antes)")
    return f"{fmt(nd)}{', às ' + nh if nh else ''}: {rot} (conta do edital: {q:g} {unid} antes da prova, em {quando_p})"
SORTEIO_POR_CANDIDATO = re.compile(r"\bsua\b|\bseu\b|cada candidat|de cada|respectiv|individual", re.I)


RECURSO_NO_TEXTO = re.compile(r"[;,]?\s*cabe recurso (?:em|no prazo de) (\d+) (horas?|dias?)( [úu]teis)?[^;]*", re.I)


def sem_recurso_vencido(rot, q, hoje):
    """Conferência de 13/12/2026, UFV 57 e 59: o resultado de 08/12, lido pelo extrator em 13/12, chegava dizendo "cabe
    recurso em 24 horas da divulgação", quando o prazo tinha acabado em 09/12. Contado da data do evento do documento,
    o prazo vencido vira "o prazo de recurso já terminou"."""
    m = RECURSO_NO_TEXTO.search(rot or "")
    i = intervalo(q.get("data") or {})[1] if m else None
    if not i:
        return rot
    n = int(m.group(1))
    if m.group(2).lower().startswith("hora"):
        fim = i + dt.timedelta(days=-(-n // 24))
    elif m.group(3):
        fim, k = i, n
        while k:
            fim += dt.timedelta(days=1)
            k -= fim.weekday() < 5
    else:
        fim = i + dt.timedelta(days=n)
    if fim >= hoje:
        return rot
    return rot[:m.start()] + f"; o prazo de recurso ({n} {m.group(2)}{m.group(3) or ''}) já terminou" + rot[m.end():]


def sorteio_ja_datado(e, eventos, d):
    """Regra geral do edital para um sorteio, sem data ("Serão realizados sorteios públicos, após a divulgação do
    resultado da prova escrita"), quando o destinatário já tem sorteio datado da mesma etapa no cronograma dele
    (UNILAB 14, áreas 06, 07 e 09, conferências de 03 e 04/11/2026: os sorteios de 09/11 já estavam na agenda, e a
    linha sem data sugeria um sorteio ainda por marcar)."""
    # Só a condicionada ("após a divulgação de..."): a relativa diz quando é para cada candidato ("2 horas antes da sua
    # apresentação", UFBA 06), o que o sorteio datado do cronograma, uma janela de vários candidatos, não diz
    # Conferência de 13/12/2026, UFG 22, área 07: a regra geral relativa ("24 horas antes de início da prova didática
    # pelo primeiro candidato") vinha logo abaixo do sorteio datado do Anexo I da área (14/12, 9h), e parecia um segundo
    # sorteio. A relativa também sai quando é um sorteio só para todos, e não um por candidato.
    forma = (e.get("data") or {}).get("forma")
    if e["tipo_evento"] not in SORTEIOS or forma not in ("condicionada", "relativa"):
        return False
    if forma == "relativa":
        txt = f"{e.get('descricao_literal') or ''} {limpa_ancora(e['data'].get('evento_ancora'))}"
        if not SORTEIO_UNICO.search(txt) or SORTEIO_POR_CANDIDATO.search(txt):
            return False
    for x in eventos:
        if x is e or x.get("estado") != "vigente" or x["tipo_evento"] not in SORTEIOS or x.get("etapa_ref") != e.get("etapa_ref"):
            continue
        if intervalo(x["data"])[0] not in ("fixa", "janela") or not intervalo(x["data"])[1]:
            continue
        if x["escopo"] == "geral" or (d is not None and d in x["escopo"]):
            return True
    return False


def companheiros(e, eventos, d, hoje=None):
    """Eventos de presença do mesmo destinatário d que acontecem antes do compromisso e (até 3 dias antes,
    ou no mesmo dia em hora anterior): vão no mesmo aviso, para ninguém chegar depois deles."""
    f, i, _, h = intervalo(e["data"])
    if e["tipo_evento"] not in COMPROMISSOS or f not in ("fixa", "janela") or not i:
        return []
    out = []
    for c in eventos:
        if c is e or c["estado"] != "vigente":
            continue
        pres = c["tipo_evento"] in TIPOS_ANTES or (c["tipo_evento"] == "outro" and PRESENCA.search(c.get("descricao_literal") or ""))
        cf, ci, _, ch = intervalo(c["data"])
        esc = c["escopo"]
        if not pres or not (esc == "geral" or (d is not None and d in esc)):
            continue
        if cf in ("relativa", "condicionada"):
            # sorteio da mesma etapa ainda sem data (UFV 48 e 49: "24 horas antes da Prova de Didática";
            # UNILAB 14: sorteio da ordem com todos presentes): vai com a condição, para o candidato saber que existe
            # só no aviso da própria prova (rodada 2: ia junto do comunicado de locais no IFMG 607 e do memorial na FMUSP 167)
            if e["tipo_evento"] == "prova" and c.get("etapa_ref") and c.get("etapa_ref") == e.get("etapa_ref") \
                    and c["tipo_evento"] != e["tipo_evento"] and not sorteio_ja_datado(c, eventos, d):
                out.append(c)
            continue
        if cf not in ("fixa", "janela") or not ci or not (i - dt.timedelta(days=DIAS_ANTES) <= ci <= i):
            continue
        if hoje and ci < hoje:  # rodada 2: presença que já passou saía em "Datas que se aproximam" (UERJ 213, UFTM 28)
            continue
        if ci == i and h and ch and ch[:5] > h[:5]:
            continue
        if ci == i and h and not ch and c["tipo_evento"] != "outro":
            continue
        out.append(c)
    return out


MINUTOS_ANTES_DO_INICIO = re.compile(r"^(\d{1,2})\s*(?:\([^)]*\)\s*)?minutos antes do in[íi]cio (?:d[ae] (?:aplica[çc][ãa]o|realiza[çc][ãa]o) )?d[ae]s? provas?\s*\.?$", re.I)
PORTOES_ANTES_DO_INICIO = re.compile(r"\b(\d{1,2}) ?(?:h|:) ?(\d{2})\D{0,12}?(\d{1,2})\s*(?:\([^)]*\)\s*)?minutos antes do in[íi]cio das provas", re.I)


def inicio_da_prova(e, eventos):
    """Hora de início da prova em minutos: a do próprio evento ou, sem ela, a que o fechamento dos portões do mesmo dia e
    da mesma etapa dá ("às 07h45, 15 (quinze) minutos antes do início das provas"). None se não há ou se há duas."""
    _, i, _, h = intervalo(e["data"])
    if minutos(h) is not None:
        return minutos(h)
    horas = set()
    for x in eventos:
        if x["estado"] != "vigente" or intervalo(x["data"])[1] != i or x["escopo"] != e["escopo"] \
                or (x.get("etapa_ref") and x.get("etapa_ref") != e.get("etapa_ref")):
            continue
        m = PORTOES_ANTES_DO_INICIO.search(x.get("descricao_literal") or "")
        if m:
            horas.add(int(m.group(1)) * 60 + int(m.group(2)) + int(m.group(3)))
    return horas.pop() if len(horas) == 1 else None


def hora_do_sorteio(c, e, eventos):
    """(hora, hora de início) do que o edital marca "N minutos antes do início das provas" quando a prova e tem dia fixo e
    início conhecido, ou None. Conferência de 25/12/2026, IFMG 1077: a linha saía sem data nem hora."""
    m = MINUTOS_ANTES_DO_INICIO.match((c["data"].get("condicao_literal") or "").strip()) if c["data"].get("forma") == "condicionada" else None
    if not m or intervalo(e["data"])[0] != "fixa":
        return None
    ini = inicio_da_prova(e, eventos)
    if ini is None or ini < int(m.group(1)):
        return None
    return tuple(f"{x // 60:02d}:{x % 60:02d}" for x in (ini - int(m.group(1)), ini))


def linha_com_data(quando, rot):
    """"<quando>: <rótulo>", sem repetir o rótulo quando a data é a condição do edital copiada do mesmo trecho
    (UERJ 227, conferência de 04/11/2026: "Divulgação da lista de pontos ... imediatamente após o resultado da prova
    escrita.: Divulgação da lista de pontos ... imediatamente após...")."""
    nq, nr = norma_titulo(quando or "").lower().strip(" ."), norma_titulo(rot or "").lower()
    if len(nq) >= 20 and nq in nr:
        return rot
    return f"{quando}: {rot}"


def texto_ev(e, hoje):
    t = texto_data(e["data"], hoje, e["tipo_evento"], e.get("etapa_ref"))
    return f"{t} ({e['_conta']})" if e.get("_conta") else t


# ---------------------------------------------------------------- prazo relativo com âncora datada
# Conferência dos alertas de 27/10/2026: o upload dos títulos da UFTM 28, Lotação 02, "até 24 horas após a
# divulgação do resultado da prova didática", com o resultado marcado para 27/10 às 17:00, saía sem data, e o
# envio do título e do resumo da UFRGS 09 (Direito), "até 4 dias antes do início do concurso", também. A
# extração não faz a conta (decisão de 12/10/2026: o extrator copia, não calcula), e o leitor a faz só quando
# ela é certa: prazo (PRAZOS, menos inscrição), em horas ou dias corridos, com a âncora identificada pela
# referência que o extrator põe entre parênteses ("resultado (didatica)", "(outro, ev-0192)") e com uma única
# data fixa da âncora para cada destinatário. Dia útil não entra, porque depende de feriado local. A mensagem
# diz que a data é a conta do edital, e de que data ela parte.
UNIDADES_CONTAVEIS = {"horas": "hora", "hora": "hora", "dias_corridos": "dia", "dias": "dia", "dia": "dia"}
TIPOS_RESOLVIVEIS = PRAZOS - {"inscricao"}
# Âncora que pode ter uma sessão por turma ou por candidato (UFTM 28: um só confinamento gravado na Lotação 04, o da
# Turma 07, e o prazo geral do plano valeria também para as outras turmas): a conta só sai com o id do evento.
SESSOES = {"prova", "confinamento", "sorteio_tema", "sorteio_ordem", "sorteio_turma", "convocacao", "outro"}
NOTA_SEM_HORA = " (a hora-limite é a mesma em que saiu a publicação de que o prazo é contado)"
# Conferência de 22/12/2026, UFERSA 030: a mensagem sai às 14h, e no último dia o prazo sem hora pode já ter fechado
NOTA_SEM_HORA_HOJE = (" (o prazo fecha hoje, na mesma hora em que saiu a publicação de que ele é contado, e pode já ter terminado:"
                      " confira a hora no documento)")
FIM_23H59 = re.compile(r"\b23\s*h\s*59|\b23:59", re.I)


def ancora_de(ancora):
    """(id do evento, tipo, etapa, fase) da referência que o extrator grava em evento_ancora, ou None quando ela
    não identifica um evento com segurança (termo desconhecido entre parênteses, dois tipos, só texto livre)."""
    s = (ancora.get("descricao") or ancora.get("literal") or ancora.get("tipo_evento") or "") if isinstance(ancora, dict) else str(ancora or "")
    s = s.strip()
    tipos = set(REGRAS) | set(NOME_EVENTO)
    if s in tipos:  # "publicacao_edital", "pagamento"
        return None, s, None, None
    m = re.search(r"\(([^()]*)\)\s*$", s)
    if not m:
        return None
    toks = [t.strip() for t in m.group(1).split(",") if t.strip()]
    evid = next((t for t in toks if re.fullmatch(r"ev-\d{4}", t)), None)
    tps = [t for t in toks if t in tipos]
    etapa = next((t for t in toks if t in NOME_ETAPA), None)
    fase = next((t for t in toks if t in ("preliminar", "final")), None)
    if "procedimento_cotas" in tps and tps.count("resultado") == 1:
        # Conferência de 21/12/2026, UFERSA 030: em "(procedimento_cotas, resultado)", "resultado" é a fase do procedimento,
        # e não um segundo tipo; o recurso de 24 horas contra a confirmação ficava sem data e fora da mensagem
        tps.remove("resultado")
        fase = "resultado"
    if any(t not in tipos and t not in NOME_ETAPA and t not in ("preliminar", "final") and t != evid for t in toks):
        return None  # "(procedimento_cotas, pcd)": qualificador que o leitor não sabe conferir
    if not tps:  # UFTM 28: "resultado (didatica)", o tipo vem antes do parêntese
        antes = s[:m.start()].strip().lower()
        tps = [antes] if antes in tipos else []
    if evid:
        return evid, None, None, None
    if len(tps) != 1:
        return None
    return None, tps[0], etapa, fase


def contrai(n):
    """'de' + artigo: 'do resultado', 'da homologação'."""
    return "do " + n[2:] if n.startswith("o ") else "da " + n[2:] if n.startswith("a ") else "de " + n


def nome_da_ancora(anc):
    """Nome curto do evento de que a conta parte, sem o "final" que o tipo põe no resultado preliminar."""
    t, fase = anc["tipo_evento"], anc.get("fase")
    if t == "resultado_final":
        return "o resultado preliminar do concurso" if fase == "preliminar" else "o resultado final"
    if t == "homologacao_inscricoes":
        return "a homologação das inscrições"
    if t == "portaria_banca":
        return "a divulgação da banca"
    if t in ("outro", "entrega_documento"):
        r = re.split(r"\s*[(,;:]", rotulo(anc), maxsplit=1)[0].strip()
        return f"o evento “{r}”" if len(r) >= 8 else "o evento de referência"
    if t == "procedimento_cotas" and fase == "resultado":
        return "o resultado do procedimento de cotas"
    n = nome_evento(anc)
    return ("o " if n.startswith(("resultado", "sorteio", "pagamento", "prazo", "confinamento", "envio")) else "a ") + n


HASH_NO_NOME = re.compile(r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{8,}\b", re.I)


def documento_da_ancora(anc, e):
    """" (Edital DVACAD FM 271 2026)": o documento em que saiu o ato de que o prazo é contado, quando é outro que não o
    do próprio prazo e o nome do arquivo o identifica (tem número, não é código gerado, não é longo)."""
    doc = (anc.get("fonte") or {}).get("documento")
    if not doc or doc == (e.get("fonte") or {}).get("documento"):
        return ""
    t = titulo_do_arquivo(doc)
    return f" ({t})" if re.search(r"\d", t) and len(t) <= 60 and not HASH_NO_NOME.search(t) else ""


def nota_da_conta(e, ref):
    """Conferência de 25/12/2026, FMUSP 152 a 199: "26/12/2026 (sábado): último dia: Recurso ..., contado da publicação do
    ato no Diário Oficial" não dizia quando o ato saiu nem em que documento, e o candidato não achava a decisão de que
    recorreria. A linha diz a conta e, quando o prazo cai no fim de semana, manda confirmar o envio: o leitor não sabe
    se o edital prorroga."""
    if not e.get("_conta"):
        return ""
    t = f"; {e['_conta']}"
    if ref.weekday() >= 5 and " depois " in e["_conta"]:
        t += f"; como o último dia cai no {DIAS[ref.weekday()]}, confirme com a instituição como e até quando enviar"
    return t


def resolver_relativas(eventos, nomes_area, hoje):
    """Eventos derivados, com a data calculada, e {id(evento original): áreas que eles cobrem}.
    O original continua na agenda; para as áreas cobertas, vale o derivado."""
    vig = [e for e in eventos if e.get("estado") == "vigente"]
    por_id = {e.get("id"): e for e in vig}
    derivados, cobre = [], {}
    for e in vig:
        d = e.get("data") or {}
        if d.get("forma") != "relativa" or e["tipo_evento"] not in TIPOS_RESOLVIVEIS:
            continue
        un = UNIDADES_CONTAVEIS.get(d.get("unidade"))
        q = d.get("quantidade")
        if not un or not isinstance(q, (int, float)) or q <= 0 or d.get("sentido") not in ("apos", "antes"):
            continue
        ref = ancora_de(d.get("evento_ancora"))
        if not ref:
            continue
        evid, tipo, etapa, fase = ref
        if evid:
            cands = [por_id[evid]] if evid in por_id else []
        elif tipo in SESSOES:
            continue  # sessão por turma ou candidato: só com a referência explícita ao evento (UFTM 28, "(ev-0116)")
        else:
            cands = [x for x in vig if x is not e and x["tipo_evento"] == tipo and not x.get("_derivado_de")
                     and (etapa is None or x.get("etapa_ref") == etapa) and (fase is None or x.get("fase") == fase)]
        cands = [x for x in cands if (x.get("data") or {}).get("forma") == "fixa" and D((x.get("data") or {}).get("data"))]
        if not cands:
            continue
        alvos = list(nomes_area) if e["escopo"] == "geral" else list(e["escopo"])

        def ancora_para(area):
            proprios = [x for x in cands if x["escopo"] != "geral" and area in x["escopo"]]
            gerais = [x for x in cands if x["escopo"] == "geral"]
            usa = proprios or gerais
            datas = {(x["data"]["data"], x["data"].get("hora")) for x in usa}
            return usa[0] if len(datas) == 1 else None

        if e["escopo"] == "geral" and not alvos:  # concurso sem vagas por área: uma âncora geral só
            g = [x for x in cands if x["escopo"] == "geral"]
            grupos = {None: g[0]} if len({(x["data"]["data"], x["data"].get("hora")) for x in g}) == 1 and g else {}
        else:
            grupos = {a: ancora_para(a) for a in alvos}
        por_ancora = collections.defaultdict(list)
        for a, anc in grupos.items():
            if anc is not None:
                por_ancora[id(anc)].append((a, anc))
        cobertas = set()
        for lst in por_ancora.values():
            anc = lst[0][1]
            ad, ah = D(anc["data"]["data"]), anc["data"].get("hora")
            sinal = 1 if d["sentido"] == "apos" else -1
            sem_hora = un == "hora" and minutos(ah) is None
            if sem_hora:
                # Conferência de 21/12/2026, UFERSA 030: "24 horas após a publicação do resultado", com o resultado de 21/12
                # sem hora no cronograma. O dia do limite é certo quando são dias inteiros (22/12); a hora é a da publicação,
                # e a linha diz isso (NOTA_SEM_HORA). Para trás, ou em horas quebradas, nem o dia é certo.
                if sinal < 0 or q % 24:
                    continue
                nd, nh = ad + dt.timedelta(days=q // 24), None
            elif un == "hora":
                t0 = dt.datetime.combine(ad, dt.time(minutos(ah) // 60, minutos(ah) % 60))
                t1 = t0 + sinal * dt.timedelta(hours=q)
                nd, nh = t1.date(), t1.strftime("%H:%M")
            else:
                nd = ad + sinal * dt.timedelta(days=q)
                nh = "23:59" if FIM_23H59.search(e.get("descricao_literal") or "") or FIM_23H59.search(str(d.get("evento_ancora"))) else None
            areas_ = [a for a, _ in lst if a is not None]
            unid = UNIDADE.get(d.get("unidade"), d.get("unidade")) if q != 1 else un
            quando = fmt(ad) + (f", às {ah}" if ah else "")
            novo = dict(e, data={"forma": "fixa", "data": nd.isoformat(), "hora": nh, "_limite": True},
                        escopo=areas_ if areas_ else "geral", _derivado_de=e.get("id"),
                        _conta=f"conta do edital: {q:g} {unid} {'depois' if sinal > 0 else 'antes'} {contrai(nome_da_ancora(anc))}, em {quando}{documento_da_ancora(anc, e)}")
            if sem_hora:
                novo["_sem_hora"] = True
                if e["escopo"] == "geral" and set(areas_) == set(nomes_area):
                    novo["escopo"] = "geral"  # a mesma conta para todas as áreas é um aviso geral só
            if anc["tipo_evento"] == "procedimento_cotas":
                novo["_ancora_cota"] = True
            derivados.append(novo)
            cobertas |= set(areas_)
        if cobertas:
            cobre[id(e)] = cobertas
        elif any(a is None for lst in por_ancora.values() for a, _ in lst):
            cobre[id(e)] = {"*"}
    return derivados, cobre


def fim_no_dia(data, hoje):
    """Hora em que uma janela de hoje termina ("23:59" se só termina depois), ou "" quando não se sabe o fim."""
    f, i, j, h = intervalo(data)
    if f == "janela":
        if j and j > hoje:
            return "23:59"
        return (data.get("fim") or {}).get("hora") or ""
    return ""


PERIODO_INSCRICAO = re.compile(r"\b(primeiro|segundo|terceiro|quarto|[1-4][ºo°])\s+per[íi]odo", re.I)
ORDINAL_PERIODO = {"1º": "primeiro", "1o": "primeiro", "1°": "primeiro", "2º": "segundo", "2o": "segundo", "2°": "segundo",
            "3º": "terceiro", "3o": "terceiro", "3°": "terceiro", "4º": "quarto", "4o": "quarto", "4°": "quarto"}


PRORROGADO = re.compile(r"prorrog", re.I)


def marcar_hora_original(eventos):
    """Conferência de 23/12/2026, UNESP 107: o despacho prorroga as inscrições "até 26/12/2026", sem hora, e o prazo original
    fechava às 17:00. O extrator não leva a hora de um ato para o outro; a mensagem diz a do prazo original, para que o
    candidato não conte com o dia inteiro. Só quando os prazos substituídos do mesmo evento têm uma única hora de fim."""
    def fim(e):
        d = e.get("data") or {}
        if d.get("forma") == "janela":
            return D((d.get("fim") or {}).get("data")), (d.get("fim") or {}).get("hora")
        return (D(d.get("data")), d.get("hora")) if d.get("forma") == "fixa" else (None, None)

    for e in eventos:
        dia, hora = fim(e)
        if e.get("estado") != "vigente" or e["tipo_evento"] not in PRAZOS or not dia or hora \
                or not PRORROGADO.search(e.get("descricao_literal") or ""):
            continue
        horas = {fim(x)[1] for x in eventos if x.get("estado") == "substituido" and x["tipo_evento"] == e["tipo_evento"]
                 and x.get("etapa_ref") == e.get("etapa_ref") and x.get("escopo") == e.get("escopo")
                 and fim(x)[0] and fim(x)[0] < dia}
        if len(horas) == 1 and None not in horas:
            e["_hora_original"] = horas.pop()


def em_quanto(d, hoje):
    n = (d - hoje).days
    return "hoje" if n == 0 else "amanhã" if n == 1 else f"em {n} dias"


def abre_e_termina(i, j, hoje):
    """"abre em 14 dias; termina em 15 dias": a contagem da janela de prazo que ainda não abriu ou abre hoje."""
    return f"abre {em_quanto(i, hoje)}; termina {em_quanto(j, hoje)}"


def janela_por_abrir(e, marco, hoje):
    """Conferência de 28/12/2026, UNIFEI 59, área 24: o envio do plano de aula, que só vale das 8h30 de 11/01 às 8h30 de
    12/01/2027, saía como "12/01/2027, até 08:30: último dia", sem o início, e o candidato podia enviar antes da hora
    (na véspera, o mesmo defeito no projeto de pesquisa desclassificava). Janela de prazo de mais de um dia cujo início
    ainda não passou sai inteira, com o início e o fim, e não como "último dia". A inscrição tem linha própria."""
    f, i, j, _ = intervalo(e["data"])
    return bool(f == "janela" and marco == "fim" and i and j and i != j and i >= hoje
                and e["tipo_evento"] in PRAZOS and e["tipo_evento"] != "inscricao")


# Conferência de 28/12/2026, grupo 8: o que o documento não diz, ou diz de forma incoerente, tem de ser sinalizado.
# UFVJM 101, área 101.2: a entrega dos títulos está marcada para 26/01 "na sessão de abertura da prova didática", e o mesmo
# cronograma põe a sessão em 25/01. O extrator registra o caso em conflitos_internos, com o campo "eventos[N]..."; o
# leitor não sabe qual das duas datas vale e manda confirmar. A descrição do conflito é nota técnica e não vai ao aluno.
NOTA_CONFLITO = " (atenção: os documentos do concurso se contradizem nesta data; confirme com a instituição)"
# UNILAB 15, área 03: prova escrita, sorteio de pontos e leitura da prova em 12/01/2027, sem hora no cronograma.
NOTA_SEM_HORARIO = " (o documento não informa o horário; confira com a instituição)"
FALA_DE_HORARIO = re.compile(r"hor[áa]rio|\b\d{1,2}\s*h(?:oras?)?\b|\b\d{1,2}[h:]\d{2}", re.I)


def marcar_conflitos(c):
    """Marca os eventos que o extrator apontou em conflitos_internos (campo "eventos[N]" ou "eventos[N].data")."""
    for ci in c.get("conflitos_internos") or []:
        m = re.match(r"eventos\[(\d+)\]", str((ci or {}).get("campo") or ""))
        if m and int(m.group(1)) < len(c["eventos"]):
            c["eventos"][int(m.group(1))]["_conflito"] = True


def sem_horario(e):
    """Compromisso com dia marcado e sem hora (prova, sorteio, sessão com presença), quando o texto não trata do horário.
    A prova de títulos, que a banca faz sem o candidato, e os prazos ficam de fora."""
    f, i, j, h = intervalo(e["data"])
    d = e["data"]
    if not i or not (f == "fixa" or (f == "janela" and i == j)) or h or (d.get("inicio") or {}).get("hora") or (d.get("fim") or {}).get("hora"):
        return False
    t, lit = e["tipo_evento"], e.get("descricao_literal") or ""
    if e.get("etapa_ref") == "titulos" or FALA_DE_HORARIO.search(lit) or SEM_CANDIDATO.search(lit):
        return False
    return t in ("prova", "sorteio_tema", "sorteio_ordem", "sorteio_turma") or (t == "outro" and bool(PRESENCA.search(lit) or LEITURA.search(lit)))


def marcar_sem_horario(eventos):
    """Marca o compromisso sem hora quando nenhum outro evento do mesmo dia e do mesmo público tem hora: se o fechamento
    dos portões ou a sessão de instalação do dia dão a hora (IFMG 1077, UFMG 2229), a mensagem já a traz."""
    vig = [e for e in eventos if e.get("estado") == "vigente"]
    com_hora = collections.defaultdict(list)
    for x in vig:
        f, i, j, h = intervalo(x["data"])
        if i and i == j and (h or (x["data"].get("fim") or {}).get("hora")):
            com_hora[i].append(x["escopo"])
    for e in vig:
        if not sem_horario(e):
            continue
        dia, esc = intervalo(e["data"])[1], e["escopo"]
        if not any(o == "geral" or esc == "geral" or set(o) & set(esc) for o in com_hora.get(dia, [])):
            e["_sem_horario"] = True


def notas_do_documento(e, periodo=False):
    return (NOTA_CONFLITO if e.get("_conflito") else "") + (NOTA_SEM_HORARIO if e.get("_sem_horario") and not periodo else "")


def item_agendado(e, marco, ref, hoje, fonte, periodo=False):
    """Item 'Datas que se aproximam' de um evento, no marco ('ini' ou 'fim') que vence em ref."""
    f, i, j, h = intervalo(e["data"])
    hi, hj = (e["data"].get("inicio") or {}).get("hora"), (e["data"].get("fim") or {}).get("hora")
    rot = sem_tempo_repetido(rotulo(e), texto_ev(e, hoje))
    individual = horario_individual(e)
    prazo = prazo_fixo(e["tipo_evento"], e["data"])
    if e["tipo_evento"] == "inscricao":
        rot = "abertura das inscrições" if marco == "ini" else "fim das inscrições"
        # Conferência de 17/12/2026, UNESP 102/2026: inscrição em dois períodos; o fim do primeiro saiu como
        # "fim das inscrições (é hoje)", e o candidato podia achar que não havia outra chance
        m = PERIODO_INSCRICAO.search(e.get("descricao_literal") or "")
        if m:
            ordinal = ORDINAL_PERIODO.get(m.group(1).lower(), m.group(1).lower())
            rot = f"{'abertura' if marco == 'ini' else 'fim'} do {ordinal} período de inscrições"
    rot += notas_do_documento(e, periodo)
    if periodo:
        quando = texto_ev(e, hoje)
        item = {"tipo": "agendado", "data": ref, "periodo": True,
                "texto": f"{quando[0].upper() + quando[1:]}: {sem_marca_de_periodo(rot)} "
                         f"(faltam {(ref - hoje).days} dias para o início do período). {AVISO_PERIODO}",
                "fonte": fonte}
    elif individual:
        item = {"tipo": "agendado", "data": ref,
                "texto": f"{texto_ev(e, hoje)}, no horário de cada candidato definido pelo sorteio: {rot} ({falta(ref, hoje)})",
                "fonte": fonte}
    elif f == "janela" and i == j:  # janela de um dia só: mostra das X às Y
        item = {"tipo": "agendado", "data": ref,
                "texto": f"{texto_ev(e, hoje)}: {rot} ({falta(ref, hoje)})", "fonte": fonte}
    elif f == "janela" and i != j and not (marco == "fim" and e["tipo_evento"] in PRAZOS):
        # UFS 08, UFRGS 08, IFMT 03: janela de dois dias com horários individuais virava só o primeiro dia
        item = {"tipo": "agendado", "data": ref,
                "texto": f"{texto_ev(e, hoje)}: {rot} ({falta(ref, hoje)})", "fonte": fonte}
    else:
        por_abrir = janela_por_abrir(e, marco, hoje)
        if (f == "janela" and marco == "fim" and e["tipo_evento"] in PRAZOS and e["tipo_evento"] != "inscricao") or (prazo and e["tipo_evento"] != "inscricao"):
            # UERJ 2026/232, conferência de 02/11/2026: entrega "imediatamente após o resultado da Prova de Aula" não é prazo
            # que corre o dia inteiro, e "último dia" levava o candidato a deixar a entrega para mais tarde
            if not por_abrir and not re.match(r"(último|ultimo) dia|prazo final|até\b", rot, re.I) \
                    and not re.search(r"imediatamente (ap[óo]s|depois)", e.get("descricao_literal") or "", re.I):  # FMUSP: "último dia: Último dia..."
                rot = f"último dia: {rot}"
        if e.get("_hora_original") and (marco == "fim" or prazo):
            rot += f" (a prorrogação não diz a hora; o prazo original fechava às {e['_hora_original']})"
        if e.get("_sem_hora"):
            rot += NOTA_SEM_HORA_HOJE if ref == hoje else NOTA_SEM_HORA
        rot += nota_da_conta(e, ref)
        hfim = (hj if f == "janela" and marco == "fim" else hi if f == "janela" else h)
        hora = f", até {hfim}" if hfim and marco == "fim" and (f == "janela" or prazo) else f", às {hfim}" if hfim else ""
        item = {"tipo": "agendado", "data": ref,
                "texto": f"{fmt(ref)}{hora}: {rot} ({falta(ref, hoje)})", "fonte": fonte}
        if por_abrir:
            item["texto"] = f"{texto_ev(e, hoje)}: {rot} ({abre_e_termina(i, j, hoje)})"
    # hora de ordenação: a que aparece no texto (UFBA 06, área 17: a consulta das 09:30 saía antes da
    # sessão das 09:00 porque a janela do "outro" ficava sem hora)
    item["hora"] = (h or "") if f == "fixa" else (hj or "") if (marco == "fim" and i != j) else (hi or "")
    # até que hora o evento ainda está de pé hoje (conferência de 04/11/2026, UFBA 06 e UFS 008): a janela que começou
    # de manhã e só termina amanhã, ou à tarde, ainda está em curso quando a rodada sai
    if ref == hoje:
        item["fim_hoje"] = fim_no_dia(e["data"], hoje)
    item["ev"] = id(e)
    if so_cota(e):
        item["so_cota"] = True
    return item


# Conferência de 02/11/2026: a mensagem da prova didática não dizia o que se faz antes ou depois dela quando o edital
# não dá data própria. UFV 47 e 48: Projeto e currículo "até 3 horas após o início da aula do primeiro candidato sorteado
# para a Prova de Didática"; UFBA 06, áreas 10 e 13: documentos "antes do início da segunda Prova do concurso"; UERJ
# 2026/243: entrega de títulos "imediatamente após o resultado da Prova de Aula". Evento crítico sem data (relativo ou
# condicionado) cuja referência cita uma prova ou um resultado que já está na mensagem vai junto, com a data dessa referência.
TEXTO_ETAPA = {"didatica": r"did[áa]tic|prova de aula|aula p[úu]blica", "escrita": r"prova escrita|prova dissertativa",
               "objetiva": r"prova objetiva", "pratica": r"prova pr[áa]tica|pr[áa]tico", "memorial": r"memorial",
               "projeto": r"projeto", "titulos": r"t[íi]tulos", "defesa_producao": r"produ[çc][ãa]o intelectual",
               "entrevista": r"entrevista"}
ORDINAL_PROVA = re.compile(r"\b(primeir|segund|terceir|quart|quint)[oa]\s+(prova|etapa)", re.I)
ORDINAIS = ["primeir", "segund", "terceir", "quart", "quint"]
RESULTADOS = {"resultado", "resultado_final"}
# "Leitura da prova escrita": cada candidato lê a própria prova (UERJ, item 9.1.1, i). Compromisso como a prova,
# sem os avisos de 7, 2 e 1 dia da presença.
LEITURA = re.compile(r"\bleitura (p[úu]blica )?da(s)? prova", re.I)


NA_MESMA_DATA = re.compile(r"^n[ao] mesm[ao] (data|dia)\b", re.I)


def referencia_sem_data(e):
    """Texto da referência de um evento relativo ou condicionado ("" para os demais)."""
    d = e.get("data") or {}
    if d.get("forma") == "relativa":
        a = d.get("evento_ancora")
        return (a.get("descricao") or a.get("literal") or "") if isinstance(a, dict) else str(a or "")
    if d.get("forma") == "condicionada":
        return d.get("condicao_literal") or ""
    return ""


def cita_a_referencia(e, p, ordem_etapas, etapas_com_prova=frozenset()):
    """O evento sem data e refere-se ao evento p da mensagem (prova ou resultado)?"""
    t = referencia_sem_data(e)
    if not t:
        return False
    if re.search(r"instala[çc]|abertura", t, re.I):
        return False  # a referência é a sessão de instalação ou de abertura, não a prova (UFMG 1632, 9.7.2.3)
    resultado = bool(re.search(r"\bresultado", t, re.I))
    if p["tipo_evento"] == "sorteio_tema":
        # UFBA 06, área 13: o cronograma não tem a prova didática, só o sorteio dos pontos dela em 04/11; o sorteio
        # marca o início da etapa para "a segunda Prova do concurso"
        m = ORDINAL_PROVA.search(t)
        if not m or resultado or p.get("etapa_ref") in etapas_com_prova:
            return False
        n = ORDINAIS.index(m.group(1).lower())
        return n < len(ordem_etapas) and ordem_etapas[n] == p.get("etapa_ref")
    if p["tipo_evento"] == "prova" and e["tipo_evento"] in ("sorteio_tema", "sorteio_ordem", "sorteio_turma") \
            and e.get("etapa_ref") and e.get("etapa_ref") == p.get("etapa_ref") and not resultado:
        return True  # UFV 47: o sorteio do ponto da didática, "24 horas antes da aula"
    if resultado != (p["tipo_evento"] in RESULTADOS) or p["tipo_evento"] not in RESULTADOS | {"prova"}:
        return False
    et = p.get("etapa_ref")
    if not et:
        return False
    ref = ancora_de((e.get("data") or {}).get("evento_ancora")) if (e.get("data") or {}).get("forma") == "relativa" else None
    if ref and ref[1] and ref[1] != p["tipo_evento"]:
        return False  # "1 hora antes do confinamento" (UFTM 28): a referência é outro evento
    if ref and ref[2]:
        return ref[2] == et
    if et in TEXTO_ETAPA and re.search(TEXTO_ETAPA[et], t, re.I):
        outras = [k for k, rx in TEXTO_ETAPA.items() if k != et and re.search(rx, t, re.I)]
        return not outras or et == "didatica"  # "aula do primeiro candidato ... Prova de Didática" pode citar outra etapa de passagem
    m = ORDINAL_PROVA.search(t)
    if m and not resultado:
        n = ORDINAIS.index(m.group(1).lower())
        return n < len(ordem_etapas) and ordem_etapas[n] == et
    return False


def critico(e):
    """Evento que não pode faltar numa mensagem que cobre o dia dele: presença, eliminação, prova,
    sorteio, confinamento e entrega de documento (conferência de 13/10)."""
    t, lit = e["tipo_evento"], e.get("descricao_literal") or ""
    if janela_longa(e) or SEM_CANDIDATO.search(lit):
        return False
    if t in CRITICOS:
        return True
    f, i, j, _ = intervalo(e["data"])
    # Conferência de 30/10/2026, IFSULDEMINAS 188: a avaliação presencial de deficiência e a heteroidentificação de 31/10
    # ("o não comparecimento exclui da concorrência às vagas reservadas") ficavam fora da mensagem de cota que já levava a
    # de 01/11. Procedimento de cotas num dia só, com comparecimento, é compromisso como a sessão de instalação.
    if t in ("outro", "procedimento_cotas"):
        return bool((f == "fixa" or i == j) and (PRESENCA.search(lit) or (t == "outro" and LEITURA.search(lit))))
    return bool(ELIMINA.search(lit)) and t not in PRAZOS and (f == "fixa" or i == j)


def regra_agendada(e, eventos, tem_res_final):
    """Regra dos avisos agendados de um evento: ([(marco, [dias de antecedência])], período). A regra vem None quando
    o evento não tem aviso agendado. É a mesma escolha que o laço de executar() fazia em linha; saiu para uma função
    em 10/12/2026 para a exportação da área do aluno (exportar_area.py) mostrar ao aluno quando ele será avisado sem
    repetir a regra. O que depende da rodada (leitura pendente, área retida) continua no laço."""
    f, i, j, _ = intervalo(e.get("data"))
    regra = REGRAS.get(e["tipo_evento"])
    presenca = e["tipo_evento"] == "outro" and (f == "fixa" or i == j) and PRESENCA.search(e.get("descricao_literal") or "")
    if presenca:
        regra = REGRA_PRESENCA
    periodo = periodo_da_prova(e) and not prova_com_dia_marcado(e, eventos)
    if not regra or f not in ("fixa", "janela") or (janela_longa(e) and not periodo):
        return None, periodo
    if periodo:
        regra = REGRA_PERIODO
    individual = horario_individual(e)
    if individual or (e["tipo_evento"] == "outro" and f == "janela" and not presenca):
        regra = [("ini" if individual else "fim", [2])]
    if prazo_fixo(e["tipo_evento"], e["data"]):  # data fixa de prazo é o último dia: todos os avisos contam do fim (UFRJ 942, recurso "até 31/10")
        regra = [("fim", sorted({n for _, ants in regra for n in ants}, reverse=True))]
    if e["tipo_evento"] == "homologacao_resultado" and tem_res_final:
        return None, periodo
    return regra, periodo


def tem_resultado_final(eventos):
    return any(e["tipo_evento"] == "resultado_final" and e["estado"] == "vigente" and intervalo(e["data"])[1]
               for e in eventos)


def maior_antecedencia(e):
    """Maior antecedência, em dias, dos avisos agendados do evento (a mesma regra do laço de alertas agendados)."""
    f, i, j, _ = intervalo(e.get("data"))
    regra = REGRAS.get(e.get("tipo_evento"))
    if e.get("tipo_evento") == "outro" and (f == "fixa" or i == j) and PRESENCA.search(e.get("descricao_literal") or ""):
        regra = REGRA_PRESENCA
    return max((n for _, ants in regra or [] for n in ants), default=0)


LIGADOS_A_INSCRICAO = {"inscricao", "isencao_pedido", "pagamento"}
NO_PEDIDO_DE_INSCRICAO = re.compile(r"(?:pedido|ato|momento|formul[áa]rio|requerimento)\s+d[ae]\s+inscri[çc][ãa]o"
                                    r"|junto\s+(?:com|[àa])\s+(?:a\s+)?inscri[çc][ãa]o", re.I)
NOTA_DOCUMENTOS_DO_PEDIDO = "; confira no edital a lista completa dos documentos do pedido de inscrição"


def enviado_com_a_inscricao(e, inscricoes):
    """Documento que o candidato envia com o pedido de inscrição: o texto diz isso, ou a janela é a da inscrição."""
    if e["tipo_evento"] != "entrega_documento":
        return False
    if NO_PEDIDO_DE_INSCRICAO.search(e.get("descricao_literal") or ""):
        return True
    f, i, j, _ = intervalo(e["data"])
    hf = (e["data"].get("fim") or {}).get("hora")
    return f == "janela" and any(intervalo(x["data"])[1:3] == (i, j) and (x["data"].get("fim") or {}).get("hora") == hf
                                 for x in inscricoes if intervalo(x["data"])[0] == "janela")


def completar(avisos, slug, c, hoje, destinos, ordem, edital, nomes_area, canceladas, retidas=frozenset()):
    """Completa as mensagens do concurso com o que não pode faltar nelas (conferência de 13/10):
    eventos críticos do destinatário entre hoje e a última data agendada da mensagem, os outros dias da
    mesma prova (UNILA 204) e os prazos que terminam hoje ou amanhã (IFMG 1077)."""
    vig = [e for e in c["eventos"] if e["estado"] == "vigente" and e["tipo_evento"] not in ("suspensao", "retomada", "cancelamento")
           and not interno_da_comissao(e) and not e.get("_resolvido")]
    por_id = {id(e): e for e in vig}
    dest = {id(e): destinos(e["escopo"], e) for e in vig}
    amanha = hoje + dt.timedelta(days=DIAS_PRAZO_PROXIMO)

    def faltantes(d, base):
        if not base:
            return []
        presentes = {x.get("ev") for x in base}
        ags = [x for x in base if x["tipo"] == "agendado" and not x.get("antes") and x.get("data")]
        # Âncoras do complemento: (público, até onde vai, só o dia). A data agendada cobre de hoje até ela. A data do aviso
        # de documento novo (conferência de 30/10/2026, UFRGS 09, Polímeros: a retificação da prova escrita de 09/11 saía
        # sem o Ato de Instalação das 08:30 do mesmo dia e sem o envio do título e resumo até 05/11) cobre o próprio dia e,
        # quando já está dentro da maior antecedência dos avisos agendados do evento, também de hoje até ela, como cobriria o
        # aviso agendado dele. A âncora de um item "só cota" só completa a mensagem de quem marcou cota.
        ancoras = [(bool(x.get("so_cota")), x["data"], False) for x in ags]
        # Conferência de 09/11/2026, UNILAB 14, áreas 06 e 09: a mensagem que só levava o aviso de documento novo (resultado
        # final da prova escrita) saía sem o sorteio do ponto das 14h do mesmo dia e sem a prova didática do dia seguinte.
        # Toda mensagem que sai para o destinatário cobre também os compromissos críticos dele de hoje e de amanhã.
        ancoras.append((all(x.get("so_cota") for x in base), hoje + dt.timedelta(days=DIAS_PRAZO_PROXIMO), False))
        # Conferência de 01/11/2026 (UERJ Seleções 229, 230, 232, 233 e 243; UFU 118, área 2): a mensagem da prova escrita
        # de 03/11 parava nela e deixava de fora o sorteio do ponto e a prova de aula de 04 e 05/11, e a do sorteio de
        # 03/11 deixava de fora a prova didática de 04/11. Compromisso crítico da mensagem cobre também os DIAS_ANTES dias
        # seguintes, para os eventos críticos do mesmo destinatário. Só compromisso próximo (até DIAS_SEQUENCIA dias): o aviso
        # de 30 ou 15 dias de uma prova não arrasta o resto do calendário.
        for x in ags:
            ev = por_id.get(x.get("ev"))
            if ev is not None and critico(ev) and (x["data"] - hoje).days <= DIAS_SEQUENCIA:
                ancoras.append((bool(x.get("so_cota")), x["data"] + dt.timedelta(days=DIAS_ANTES), False))
        for x in base:
            if x["tipo"] in ("data_nova", "mudanca") and x.get("data_ev") and x["data_ev"] >= hoje:
                ancoras.append((bool(x.get("so_cota")), x["data_ev"], not x.get("na_janela")))
        provas = [(por_id[x["ev"]], x["data"]) for x in ags if x.get("ev") in por_id and por_id[x["ev"]]["tipo_evento"] == "prova"]

        def cobre(dia, cota):
            return any((dia == ate if so_dia else hoje <= dia <= ate) for c_, ate, so_dia in ancoras if cota or not c_)

        out = []
        for e in vig:
            ds = dest[id(e)]
            if id(e) in presentes or not (None in ds or (d is not None and d in ds)):
                continue
            f, i, j, h = intervalo(e["data"])
            if f not in ("fixa", "janela") or not i:
                continue
            fonte = dict(e.get("fonte") or {})
            fonte["documento"] = fonte.get("documento") or edital
            item, de_cota = None, False
            if ancoras and critico(e):
                continua = e["tipo_evento"] == "prova" and any(
                    p.get("etapa_ref") == e.get("etapa_ref") and p["escopo"] == e["escopo"] and p is not e
                    and ref < i <= ref + dt.timedelta(days=DIAS_ANTES) for p, ref in provas)
                if continua or cobre(i, True):
                    # prazo com data fixa (a data calculada do envio da UFRGS 09) é "até 23:59", como no aviso agendado
                    item = item_agendado(e, "fim" if prazo_fixo(e["tipo_evento"], e["data"]) else "ini", i, hoje, fonte)
                    item["continua"] = bool(continua and not cobre(i, True))
                    de_cota = not continua and not cobre(i, False)
                elif e["tipo_evento"] == "entrega_documento" and j and cobre(j, True):
                    item = item_agendado(e, "fim", j, hoje, fonte)
                    de_cota = not cobre(j, False)
                elif f == "janela" and j and i < hoje <= j and cobre(hoje, True):
                    # Conferência de 04/11/2026, UFS 008, área 03: o sorteio do ponto dos candidatos 01 a 07 foi em 03/11 e o
                    # dos candidatos 08 a 15 é hoje; a janela começou ontem e ficava fora da mensagem da prova de hoje e amanhã
                    item = item_agendado(e, "ini", hoje, hoje, fonte)
                    de_cota = not cobre(hoje, False)
                if item is not None and de_cota:
                    item["so_cota"] = True
            if item is None and e["tipo_evento"] in PRAZOS and hoje <= (j or i) <= amanha and i <= amanha:
                item = item_agendado(e, "fim", j or i, hoje, fonte)
            if item is not None:
                item["ordem"] = ordem.get(id(e), 0)
                item["completa"] = True
                out.append(item)
        # Conferência de 28/12/2026, UFCSPA 118, área 02 (e área 07 na de 27/12): a prova didática de 26/01 entrava pelo
        # complemento, e a de 28/01, dos candidatos 09 a 15, ficava de fora, a 31 dias; quem dá a aula no segundo dia lia só
        # a data do primeiro. Quando um dia da prova de uma etapa está na mensagem, por qualquer caminho, os outros dias da
        # mesma etapa e do mesmo escopo, até DIAS_SEQUENCIA dias depois, entram junto, em cadeia.
        mudou = True
        while mudou:
            mudou = False
            ja = presentes | {x.get("ev") for x in out}
            dias = provas + [(por_id[x["ev"]], x["data"]) for x in out if x.get("ev") in por_id
                             and por_id[x["ev"]]["tipo_evento"] == "prova" and x.get("data")]
            for e in vig:
                ds = dest[id(e)]
                if id(e) in ja or e["tipo_evento"] != "prova" or not critico(e) or not (None in ds or (d is not None and d in ds)):
                    continue
                f, i, j, h = intervalo(e["data"])
                if f not in ("fixa", "janela") or not i or not any(
                        p.get("etapa_ref") == e.get("etapa_ref") and p["escopo"] == e["escopo"] and p is not e
                        and ref < i <= ref + dt.timedelta(days=DIAS_SEQUENCIA) for p, ref in dias):
                    continue
                fonte = dict(e.get("fonte") or {})
                fonte["documento"] = fonte.get("documento") or edital
                item = item_agendado(e, "ini", i, hoje, fonte)
                item.update(ordem=ordem.get(id(e), 0), completa=True, continua=True)
                out.append(item)
                mudou = True
        out += ligados_a_inscricao(d, base + out)
        out += resultados_com_hora(d, base + out)
        out += presencas_do_dia_da_prova(d, base + out)
        out += alvos_do_comparecimento(d, base + out)
        out += atrelados(d, base + out)
        return out

    def ligados_a_inscricao(d, its):
        """Conferência de 28/12/2026. A linha da inscrição saía sozinha e escondia o prazo que vence antes ou junto dela:
        na UFR 19, a abertura (28/12 a 25/01) sem o pedido de isenção, que abre no mesmo dia e termina em 01/01; na UFLA
        144 e na UNESP 821 (FCA), o fim das inscrições sem o pagamento da taxa, que vence no mesmo dia e hora; no IME-USP
        038, o último dia para anexar o memorial e o resumo sem dizer que é também o fim das inscrições. Inscrição, pedido
        de isenção, pagamento da taxa e documento enviado com o pedido de inscrição formam um grupo: quando a mensagem
        traz a linha de um deles, os outros que vencem de hoje até a data que essa linha cita vão junto."""
        def fim(e):
            _, i_, j_, _ = intervalo(e["data"])
            return j_ or i_

        meus = [e for e in vig if (None in dest[id(e)] or (d is not None and d in dest[id(e)]))
                and intervalo(e["data"])[0] in ("fixa", "janela") and fim(e)]
        inscricoes = [e for e in meus if e["tipo_evento"] == "inscricao"]
        grupo = [e for e in meus if e["tipo_evento"] in LIGADOS_A_INSCRICAO or enviado_com_a_inscricao(e, inscricoes)]
        ids = {id(e) for e in grupo}
        citadas = [fim(por_id[x["ev"]]) for x in its if x.get("tipo") == "agendado" and not x.get("antes")
                   and x.get("ev") in ids and x.get("data") and x["data"] >= hoje and not x.get("so_cota")]
        if not citadas:
            return []
        presentes = {x.get("ev") for x in its}
        out = []
        for e in grupo:
            if id(e) in presentes or not (hoje <= fim(e) <= max(citadas)):
                continue
            fonte = dict(e.get("fonte") or {})
            fonte["documento"] = fonte.get("documento") or edital
            item = item_agendado(e, "fim", fim(e), hoje, fonte)
            item.update(ordem=ordem.get(id(e), 0), completa=True)
            out.append(item)
        # IME-USP 038: o pedido de inscrição leva outros documentos além dos que têm linha própria (identidade, quitação
        # eleitoral e militar, prova do título), e o esquema não os guarda; a linha da inscrição manda conferir a lista
        if any(por_id[x["ev"]]["tipo_evento"] == "entrega_documento" for x in its + out if x.get("ev") in ids):
            for x in its + out:
                e = por_id.get(x.get("ev"))
                if e is not None and e["tipo_evento"] == "inscricao" and ": fim d" in x["texto"] and NOTA_DOCUMENTOS_DO_PEDIDO not in x["texto"]:
                    k_ = x["texto"].rfind(" (")
                    x["texto"] = x["texto"][:k_] + NOTA_DOCUMENTOS_DO_PEDIDO + x["texto"][k_:]
        return out

    def resultados_com_hora(d, its):
        """Conferências de 03 e 04/11/2026 (UERJ Seleções 234, 237 e 250): a mensagem levava a entrega dos títulos
        "imediatamente após o resultado da Prova de Aula" e o sorteio da prova prática, e deixava de fora o resultado com
        hora marcada no mesmo dia (15:00, 15h, 09:00), que é o marco da sessão. Resultado com data e hora fixas num dia
        que a mensagem já cobre com outro compromisso vai junto."""
        presentes = {x.get("ev") for x in its}
        dias = {x["data"] for x in its if x.get("tipo") == "agendado" and not x.get("antes") and x.get("data")
                and x["data"] >= hoje}
        if not dias:
            return []
        out = []
        for e in vig:
            if id(e) in presentes or e["tipo_evento"] not in RESULTADOS or SEM_CANDIDATO.search(e.get("descricao_literal") or ""):
                continue
            ds = dest[id(e)]
            if not (None in ds or (d is not None and d in ds)):
                continue
            f, i, j, h = intervalo(e["data"])
            if f != "fixa" or not i or not h or i not in dias:
                continue
            fonte = dict(e.get("fonte") or {})
            fonte["documento"] = fonte.get("documento") or edital
            item = item_agendado(e, "ini", i, hoje, fonte)
            item.update(ordem=ordem.get(id(e), 0), completa=True)
            if all(x.get("so_cota") for x in its if x.get("data") == i):
                item["so_cota"] = True
            presentes.add(id(e))
            out.append(item)
        return out

    def prova_em_outra_data(e, p, d):
        """"; a prova didática é em outra data, ...", para o sorteio feito no dia da prova de outra etapa."""
        et = e.get("etapa_ref")
        if not et or et == p.get("etapa_ref"):
            return ""
        pi = intervalo(p["data"])[1]
        depois = [x for x in vig if x["tipo_evento"] == "prova" and x.get("etapa_ref") == et and intervalo(x["data"])[1]
                  and (None in dest[id(x)] or (d is not None and d in dest[id(x)]))]
        if len(depois) != 1 or intervalo(depois[0]["data"])[1] <= pi:
            return ""
        return f"; a {nome_evento(depois[0])} é em outra data: {texto_ev(depois[0], hoje)}"

    def atrelados(d, its):
        """Evento crítico sem data cuja referência é uma prova ou um resultado da mensagem (conferência de 02/11/2026)."""
        presentes = {x.get("ev") for x in its}
        provas_d = sorted(((intervalo(e["data"])[1], e.get("etapa_ref")) for e in vig if e["tipo_evento"] in ("prova", "sorteio_tema")
                           and e.get("etapa_ref") and intervalo(e["data"])[1]
                           and (None in dest[id(e)] or (d is not None and d in dest[id(e)]))), key=lambda x: x[0])
        ordem_etapas = []
        for _, et in provas_d:
            if et not in ordem_etapas:
                ordem_etapas.append(et)
        etapas_com_prova = {e.get("etapa_ref") for e in vig if e["tipo_evento"] == "prova" and e.get("etapa_ref")
                            and (None in dest[id(e)] or (d is not None and d in dest[id(e)]))}
        refs = []
        for x in sorted((x for x in its if x["tipo"] == "agendado" and x.get("data") and not x.get("antes")
                                and not x.get("periodo")),
                        key=lambda x: (x["data"], (x.get("hora") or "99:99")[:5])):
            p = por_id.get(x.get("ev"))
            # o sorteio com a hora calculada pelo início da prova não tem data própria e não serve de referência
            if p is not None and intervalo(p["data"])[1] and x["data"] >= hoje and p["tipo_evento"] in RESULTADOS | {"prova", "sorteio_tema"}:
                refs.append((p, x))
        out = []
        for e in vig:
            if id(e) in presentes or (e.get("data") or {}).get("forma") not in ("relativa", "condicionada"):
                continue
            if not (e["tipo_evento"] in CRITICOS or (e["tipo_evento"] == "outro" and PRESENCA.search(e.get("descricao_literal") or ""))):
                continue
            ds = dest[id(e)]
            if not (None in ds or (d is not None and d in ds)) or sorteio_ja_datado(e, vig, d):
                continue
            for p, x in refs:
                if p is e or not cita_a_referencia(e, p, ordem_etapas, etapas_com_prova):
                    continue
                apos = (e["data"].get("forma") == "relativa" and e["data"].get("sentido") == "apos") or \
                    bool(re.search(r"\bap[óo]s\b|depois", referencia_sem_data(e), re.I))
                _, pi, _, ph = intervalo(p["data"])
                ref = f"{fmt(pi)}" + (f", às {ph}" if ph else "")
                fonte = dict(e.get("fonte") or {})
                fonte["documento"] = fonte.get("documento") or edital
                rot = re.sub(r"[\s\-–—:;,]+$", "", sem_tempo_repetido(rotulo(e), texto_ev(e, hoje)))
                item = {"tipo": "agendado", "data": x["data"], "hora": "99:98" if apos else "", "antes": not apos,
                        "ev": id(e), "ordem": ordem.get(id(e), 0), "completa": True, "atrelado": True, "ref_ev": id(p),
                        "texto": f"{linha_com_data(texto_ev(e, hoje), rot)} (a referência é {corta(rotulo(p), 70)}, em {ref})",
                        "fonte": fonte}
                rel = sorteio_relativo_datado(e, p, vig, d)
                if rel and rel[0] >= hoje:
                    item["texto"] = linha_do_sorteio_relativo(e, p, rel, hoje)
                    if rel[2]:  # a conta dá o dia: a linha passa a ter data própria
                        item.update(data=rel[0], hora=rel[1] or "", antes=False)
                if NA_MESMA_DATA.search(referencia_sem_data(e)) and p["tipo_evento"] == "prova":
                    # Conferência de 25/12/2026, IFMG 1077: a regra saía no lugar da data, e o sorteio do tema da didática no dia
                    # da objetiva parecia dizer que a didática também era nesse dia
                    item["texto"] = f"{fmt(pi)}, {texto_ev(e, hoje)}: {rot}{prova_em_outra_data(e, p, d)} ({falta(pi, hoje)})"
                if x.get("so_cota") or so_cota(e):
                    item["so_cota"] = True
                presentes.add(id(e))
                out.append(item)
                break
        return out

    def presencas_do_dia_da_prova(d, its):
        """Conferência de 15/11/2026 (UFRPE 21, turnos 3 e 4): a mensagem levava a prova didática de 16/12, que continua a
        de 15/12, e deixava de fora o fechamento do acesso de 16/12 às 8h e às 14h (item 20.4: quem não chega no horário é
        eliminado), embora levasse os de 15/12. A presença do mesmo dia da prova (companheiros) vai junto dela.
        Conferência de 21/12/2026 (UFCSPA 118, área 09): a mensagem levava a didática de 22/01, que continua a de 20/01, e
        deixava de fora o sorteio do ponto dela, na véspera (21/01, a ausência elimina). A prova que entrou por continuação
        traz também o que a antecede nos DIAS_ANTES dias, como o aviso agendado dela traria."""
        presentes = {x.get("ev") for x in its}
        out = []
        for x in list(its):
            p = por_id.get(x.get("ev"))
            if p is None or x.get("tipo") != "agendado" or x.get("antes") or not x.get("data") or x["data"] < hoje \
                    or p["tipo_evento"] not in ("prova", "entrega_documento"):
                continue
            for e in companheiros(p, vig, d, hoje):
                f, i, _, h = intervalo(e["data"])
                if id(e) in presentes or f not in ("fixa", "janela") or (i != x["data"] and not x.get("continua")):
                    continue
                ds = dest[id(e)]
                if not (None in ds or (d is not None and d in ds)):
                    continue
                fonte = dict(e.get("fonte") or {})
                fonte["documento"] = fonte.get("documento") or edital
                item = item_agendado(e, "ini", i, hoje, fonte)
                item.update(ordem=ordem.get(id(e), 0), completa=True)
                if x.get("so_cota") or so_cota(e):
                    item["so_cota"] = True
                presentes.add(id(e))
                out.append(item)
        return out

    def alvos_do_comparecimento(d, its):
        """Conferência de 01/11/2026 (UERJ 227, 244 e Seleções 237, 239, 246 e 250): a mensagem dizia "comparecimento
        obrigatório 30 minutos antes da leitura da prova escrita" e não dizia quando era a leitura. O evento a que o
        comparecimento se refere (o mesmo dia, até uma hora depois, a mesma etapa) vai junto."""
        presentes = {x.get("ev") for x in its}
        out = []
        for x in its:
            p = por_id.get(x.get("ev"))
            if p is None or not ANTES_DE.search(p.get("descricao_literal") or ""):
                continue
            pf, pi, _, ph = intervalo(p["data"])
            if pf != "fixa" or not pi or minutos(ph) is None:
                continue
            for e in vig:
                if id(e) in presentes or e is p:
                    continue
                ds = dest[id(e)]
                if not (None in ds or (d is not None and d in ds)):
                    continue
                f, i, _, h = intervalo(e["data"])
                if f not in ("fixa", "janela") or i != pi or minutos(h) is None \
                        or not (0 < minutos(h) - minutos(ph) <= 60) \
                        or (e.get("etapa_ref") and p.get("etapa_ref") and e.get("etapa_ref") != p.get("etapa_ref")):
                    continue
                fonte = dict(e.get("fonte") or {})
                fonte["documento"] = fonte.get("documento") or edital
                item = item_agendado(e, "ini", i, hoje, fonte)
                item.update(ordem=ordem.get(id(e), 0), completa=True)
                if x.get("so_cota"):
                    item["so_cota"] = True
                presentes.add(id(e))
                out.append(item)
        return out

    gerais = avisos.get((slug, None), [])
    # com áreas retidas, o que é geral chegaria também a elas: só as áreas não retidas são completadas
    novos_gerais = faltantes(None, gerais) if not retidas else []
    if novos_gerais:
        avisos[(slug, None)].extend(novos_gerais)
        gerais = avisos[(slug, None)]
    alvos = {d for (s_, d) in list(avisos) if s_ == slug and d is not None and d not in retidas}
    if any(x["tipo"] == "agendado" or x.get("data_ev") for x in gerais):
        alvos |= {a for a in nomes_area if a not in canceladas and a not in retidas}
    for d in sorted(alvos):
        its = faltantes(d, gerais + avisos.get((slug, d), []))
        if its:
            avisos[(slug, d)].extend(its)
    # Conferência de 01/11/2026, UFERSA 030: a prova escrita de 22/11, geral para os Grupos I, II e III, entrava pelo
    # complemento nas mensagens das áreas dos Grupos I e II (que já iam até a didática deles) e não na mensagem das "demais
    # áreas", a do Grupo III, que só tinha a divulgação das bancas. Evento geral que completa a mensagem de alguma área
    # passa a ir na mensagem geral, que chega a todas; sem mensagem geral no dia, ou com áreas retidas, fica como estava.
    if gerais and not retidas:
        promovidos = collections.OrderedDict()
        for d in sorted(alvos):
            for x in avisos.get((slug, d), []):
                e = por_id.get(x.get("ev"))
                # Conferência de 04/11/2026, UFBA 06: o atrelado geral ("2 horas antes da apresentação") cita a prova de
                # uma área; promovido, ia às outras áreas com a referência da prova que não é delas
                ref_area = x.get("ref_ev") in dest and None not in dest[x["ref_ev"]]
                if x.get("completa") and e is not None and None in dest[id(e)] and not ref_area:
                    if x["ev"] not in promovidos or (promovidos[x["ev"]].get("so_cota") and not x.get("so_cota")):
                        promovidos[x["ev"]] = x
        ja = {x.get("ev") for x in gerais}
        novos = [x for k, x in promovidos.items() if k not in ja]
        if novos:
            avisos[(slug, None)].extend(novos)
            for d in sorted(alvos):
                k = (slug, d)
                if k in avisos:
                    avisos[k] = [x for x in avisos[k] if not (x.get("completa") and x.get("ev") in promovidos)]
                    if not avisos[k]:
                        del avisos[k]


def sombras(eventos):
    """{id(evento): áreas em que um evento vigente de escopo mais estreito, do mesmo tipo, etapa e fase,
    substitui este} (regra 10 de datas-e-presenca, 12/10/2026)."""
    vig = [e for e in eventos if e.get("estado") == "vigente"]
    out = {}
    for g in vig:
        t = g["tipo_evento"]
        if t not in SUBSTITUIVEIS or (t == "prova" and not g.get("etapa_ref")):
            continue
        chave = (t, g.get("etapa_ref"), g.get("fase"))
        x = set()
        for e in vig:
            if e is g or e["escopo"] == "geral" or (e["tipo_evento"], e.get("etapa_ref"), e.get("fase")) != chave:
                continue
            if g["escopo"] == "geral" or set(e["escopo"]) < set(g["escopo"]):
                x |= set(e["escopo"])
        if x:
            out[id(g)] = x
    return out


def janela_longa(e):
    f, i, j, _ = intervalo(e["data"])
    return f == "janela" and i and j and (j - i).days > JANELA_LONGA and e["tipo_evento"] in PONTUAIS


def periodo_da_prova(e):
    """Prova cujo edital dá só um período longo, e não o dia (IFMG 1077, UFSM 221)."""
    return e["tipo_evento"] == "prova" and janela_longa(e)


def prova_com_dia_marcado(e, eventos):
    """Outra prova vigente da mesma etapa e do mesmo escopo, com dia marcado: o edital dá a data, e o aviso
    'só o período' seria falso. Escopo mais estreito já é tratado por sombras()."""
    for x in eventos:
        if x is e or x["estado"] != "vigente" or x["tipo_evento"] != "prova" or periodo_da_prova(x) \
                or x.get("etapa_ref") != e.get("etapa_ref") or x["escopo"] != e["escopo"]:
            continue
        f, i, _, _ = intervalo(x["data"])
        if f in ("fixa", "janela") and i:
            return True
    return False


def sem_marca_de_periodo(rot):
    """O literal do cronograma traz '(período para) Realização da Prova...'; o texto da data já diz que é período."""
    r = re.sub(r"^\(\s*per[íi]odo[^)]*\)\s*", "", rot or "", flags=re.I).strip()
    return r[0].upper() + r[1:] if r else rot


def horario_individual(e):
    """Entrega no horário do sorteio de cada candidato (UFBA): a janela junta horários de pessoas
    diferentes e não tem "fim do prazo" que valha para todos."""
    t = (e.get("descricao_literal") or "").lower()
    return e["tipo_evento"] == "entrega_documento" and any(
        s in t for s in ("cada candidat", "horário do sorteio", "horario do sorteio", "seu ponto", "sorteio do ponto", "após o sorteio", "apos o sorteio"))


ANEXO_RETIFICADO = re.compile(r"^\W*anexo\s+[IVXLC\d]+\b.*?(?:\bretificad[oa]s?\s+pel[oa]s?\s+(?:edita(?:l|is)\s+de\s+)?retifica[çc][ãa]o"
                              r"|\(\s*retifica[çc][ãa]o)\s+(?:n[ºo°.]*\s*)?0*(\d+)", re.I)


def anexo_de_retificacao(titulo):
    """Número da retificação que atualizou o anexo, quando o título do documento é o de um anexo do edital republicado
    por ela ("Anexo V - Temas para a Prova Didática (retificado pelo Edital de Retificação nº 6/PROGEP/UFMT/2026)")."""
    m = ANEXO_RETIFICADO.search(str(titulo or ""))
    return m.group(1) if m else None


VAGA_RESERVADA = re.compile(r"^(?!.*ampla concorr).*(?:vagas? especia|vagas? reservad|(?:para|às|aos) (?:as |os )?(?:pessoas|candidat[oa]s) (?:negr|pret|ind[íi]gen|quilombol|com defici))", re.I)
PROVISORIO = re.compile(r"provis[óo]ri|prelimin", re.I)


def so_passado(eventos, cam, hoje):
    """O documento só traz datas que já passaram (todas as datas dele, vigentes ou substituídas, antes de hoje)."""
    fins = [(intervalo(e["data"])[2] or intervalo(e["data"])[1]) for e in eventos
            if (e.get("fonte") or {}).get("documento") == cam and not e.get("_derivado_de")]
    return bool(fins) and all(f is not None and f < hoje for f in fins)


DATA_DA_PROVA = re.compile(r"\b(?:provas?|aulas?|apresenta[çc][ãõao]+e?s?|did[áa]tica)\s+(?:d[oea]s?\s+)?(?:dias?\s+)?(\d{1,2})/(\d{1,2})/(\d{4})", re.I)


def sorteio_passado(eventos, cam, tri, titulo, hoje):
    """Documento de sorteio cujas datas já passaram: as do próprio documento ou, sem evento, a data das provas que o
    título ou o número literal da triagem cita ("Provas do dia 31/10/2026")."""
    if so_passado(eventos, cam, hoje):
        return True
    if any((e.get("fonte") or {}).get("documento") == cam for e in eventos):
        return False
    datas = []
    for txt in (val(tri.get("numero_literal")), titulo):
        for d_, m_, a_ in DATA_DA_PROVA.findall(str(txt or "")):
            try:
                datas.append(dt.date(int(a_), int(m_), int(d_)))
            except ValueError:
                pass
    return bool(datas) and all(x < hoje for x in datas)


def so_preliminar_no_dia(eventos, dia, esc):
    """No dia da publicação, o cronograma do mesmo escopo só tem resultado preliminar previsto."""
    if not dia:
        return False
    fases = {e.get("fase") for e in eventos if e.get("estado") == "vigente" and e["tipo_evento"] in ("resultado", "resultado_final")
             and intervalo(e["data"])[1] == dia
             and (esc == "geral" or e["escopo"] == "geral" or (isinstance(esc, list) and set(esc) & set(e["escopo"])))}
    return fases == {"preliminar"}


def nome_etapa(ref):
    return NOME_ETAPA.get(ref, (ref or "").replace("_", " "))


def nome_evento(e):
    t, ref, fase = e["tipo_evento"], e.get("etapa_ref"), e.get("fase")
    qual = {"preliminar": " preliminar", "final": " final"}.get(fase, "")
    if t == "prova" and ref:
        return nome_etapa(ref)
    if t == "sorteio_tema" and ref:
        return f"sorteio do tema da {nome_etapa(ref)}"
    if t == "resultado" and ref:
        return f"resultado{qual} da {nome_etapa(ref)}"
    if t == "convocacao" and ref:
        return f"convocação para a {nome_etapa(ref)}"
    if t == "entrega_documento" and e.get("descricao_literal"):
        d = re.sub(r"\s+", " ", e["descricao_literal"]).strip().rstrip(".;:")
        return d if len(d) <= 110 else d[:107].rsplit(" ", 1)[0] + "..."
    if t in ("resultado", "homologacao_inscricoes", "isencao_resultado", "homologacao_resultado"):
        return NOME_EVENTO.get(t, t.replace("_", " ")) + qual
    return NOME_EVENTO.get(t, t.replace("_", " "))


def doc_da_area(item, area, novos, triagem):
    """Evento que vale para várias áreas mas veio no documento de uma só (UNILAB 14, 20/10: prazo de desistência da
    reserva no cronograma de Saúde da Mulher, valendo também para Métodos de Imagem e Psiquiatria): a área de fora
    não pode ler "Novo documento publicado: <outra área>". Se ela tem um único documento novo do mesmo tipo, o aviso
    cita esse; senão fica como está."""
    def esc(p):
        v = (triagem.get(p) or {}).get("escopo") or {}
        return v.get("valor") if isinstance(v, dict) else None
    ed = esc(item["doc"])
    if area is None or not isinstance(ed, list) or area in ed:
        return item
    tipo = (triagem.get(item["doc"]) or {}).get("tipo")
    proprios = [p for p in novos if (triagem.get(p) or {}).get("tipo") == tipo and isinstance(esc(p), list) and area in esc(p)]
    return dict(item, doc=proprios[0]) if len(proprios) == 1 else item


def literal_da_alteracao(alt):
    """A retificação cita o item alterado como "texto do edital | data" (leia_se e onde_se_le). Quando o evento
    não está no cadastro, o que o candidato lê é esse texto, e não o nome interno do tipo (IFSULDEMINAS 188,
    UEMA: "Outro", "Procedimento cotas")."""
    for k in ("leia_se", "onde_se_le"):
        t = alt.get(k)
        if isinstance(t, str) and " | " in t:
            t = re.sub(r"\s+", " ", t.rsplit(" | ", 1)[0]).strip()
            if len(t) >= 8:
                return t
    return None


def evento_vigente_da_retificacao(eventos, ev, cam, valor_novo=None, escopo=None):
    """Quando a retificação troca um evento por outro, o aviso descreve o evento vigente da mesma
    retificação, não o literal antigo (IFSULDEMINAS 188, conferência de 20/10: o ev-0050, de 4 vias
    entregues à banca, virou o ev-0156, de envio em PDF até uma hora antes). Sem um único candidato, fica o evento dado.

    Com a data nova da alteração (valor_novo), o evento escolhido tem de ter essa data, ainda que já tenha
    sido substituído por um documento posterior (conferência de 20/11/2026, IFSULDEMINAS 188: o recurso de
    PcD e PI de 20/11 virou "Recurso contra o Resultado Preliminar do Concurso Público", que é de 29/12,
    porque o evento certo já tinha sido trocado pelo resultado de 18/11 e o único vigente com a mesma chave era outro)."""
    if ev.get("estado") != "substituido":
        return ev

    def esc(x):
        return frozenset(x) if isinstance(x, list) else x

    alvo = esc(escopo if escopo is not None else ev.get("escopo"))
    mesmos = [x for x in eventos
              if x is not ev and x["tipo_evento"] == ev["tipo_evento"]
              and x.get("etapa_ref") == ev.get("etapa_ref") and x.get("fase") == ev.get("fase")
              and (x.get("fonte") or {}).get("documento") == cam]
    if valor_novo is not None and isinstance(valor_novo, dict) and "forma" in valor_novo:
        cd = chave_data(valor_novo)
        com_data = [x for x in mesmos if x.get("data") is not None and chave_data(x["data"]) == cd]
        for grupo in ([x for x in com_data if esc(x.get("escopo")) == alvo],
                      [x for x in com_data if esc(x.get("escopo")) == esc(ev.get("escopo"))]):
            if len(grupo) == 1:
                return grupo[0]
    novos = [x for x in mesmos if x.get("estado") == "vigente" and x.get("escopo") == ev.get("escopo")]
    if len(novos) == 1:
        x = novos[0]
        if valor_novo is not None and isinstance(valor_novo, dict) and "forma" in valor_novo \
                and x.get("data") is not None and chave_data(x["data"]) != chave_data(valor_novo):
            return ev  # o único vigente tem outra data: é outro evento, e o literal antigo engana menos
        return x
    return ev


def chave_evento(e):
    return json.dumps([e["tipo_evento"], e.get("etapa_ref"), e.get("fase"), e["escopo"],
                       e.get("modalidade"), re.sub(r"\s+", " ", e.get("descricao_literal") or "").strip()],
                      ensure_ascii=False)


def chave_data(data):
    f, i, j, h = intervalo(data)
    if f in ("fixa", "janela"):
        return f"{f}:{i}:{j}:{h or ''}"
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


# ---------------------------------------------------------------- leitura

def ler_concursos(vigia):
    """Extrações por concurso. Membro de pacote (UEMA, UNIFESP, Unimontes...) não tem
    triagem própria: usa a do pacote, filtrada pelos documentos que valem para ele."""
    pac_f = os.path.join(vigia, "extracoes", "pacotes.json")
    pacotes = json.load(open(pac_f)) if os.path.exists(pac_f) else {}
    dono = {m: p for p, ms in pacotes.items() for m in ms}
    out = {}
    for f in sorted(glob.glob(os.path.join(vigia, "extracoes", "*", "concurso-*.json"))):
        slug = os.path.basename(os.path.dirname(f))
        c = json.load(open(f))
        tri = os.path.join(os.path.dirname(f), f"triagem-{slug}.json")
        if os.path.exists(tri):
            c["_triagem"] = json.load(open(tri))
        elif slug in dono:
            tp = os.path.join(vigia, "extracoes", dono[slug], f"triagem-{dono[slug]}.json")
            lista = json.load(open(tp)) if os.path.exists(tp) else []
            c["_triagem"] = []
            for x in lista:
                esc = (x.get("escopo") or {}).get("valor")
                if esc == "geral" or (isinstance(esc, list) and slug in esc):
                    x = dict(x, escopo={"valor": "geral", "fonte": None})
                    c["_triagem"].append(x)
        else:
            c["_triagem"] = []
        c["_slug"] = slug
        out[slug] = c
    return out


def areas(c):
    out = {}
    v = c.get("vagas")
    lista = v if isinstance(v, list) else (v or {}).get("areas", []) if isinstance(v, dict) else []
    for a in lista:
        cod = (a.get("codigo") or {}).get("numero") or (a.get("codigo") or {}).get("literal")
        if cod:
            out[str(cod)] = a.get("area_conhecimento") or a.get("unidade") or f"área {cod}"
    return out


def lotacoes(c):
    """{código da área: unidade de lotação da vaga}, quando o quadro de vagas a dá (IFMT 03: "Confresa")."""
    v = c.get("vagas")
    lista = v if isinstance(v, list) else (v or {}).get("areas", []) if isinstance(v, dict) else []
    out = {}
    for a in lista:
        cod = (a.get("codigo") or {}).get("numero") or (a.get("codigo") or {}).get("literal")
        u = val(a.get("unidade"))
        if cod and isinstance(u, str) and u.strip():
            out[str(cod)] = u.strip()
    return out


def norma_titulo(t):
    t = unicodedata.normalize("NFD", t or "")
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).lower()
    t = re.sub(r"\((?:retificad[oa]|novo|nova)[^)]*\)", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def areas_do_documento(titulo, nomes_area):
    """Códigos das áreas que o título de um documento pendente cita pelo nome (UFBA 06: "PERSPECTIVAS INDÍGENAS
    NAS ARTES (RETIFICADO)"). None quando o título não casa com nenhuma área: aí a retenção vale para o concurso todo."""
    t = norma_titulo(titulo)
    if len(t) < 8:
        return None
    achadas = {cod for cod, nome in nomes_area.items()
               if len(norma_titulo(nome)) >= 8 and (norma_titulo(nome) in t or t in norma_titulo(nome))}
    return achadas or None


def nome_concurso(c):
    sig = val(c.get("sigla")) or val(c.get("instituicao")) or c["_slug"]
    ed = val(c.get("numero_edital"))
    if not ed:  # rodada 2: UERJ 244 e 255 sem número saíam os dois como "UERJ"
        m = re.match(r".*?-(\d+)-(\d{4})$", c["_slug"])
        ed = f"{m.group(1)}/{m.group(2)}" if m else None
    if not ed:
        # Seção 19/24 (10/12/2026): UFSJ ("Edital de 25 de agosto de 2026"), UERJ SEI 005868 e UENF LAMAV não têm número
        # em nenhum documento, e o nome saía só com a sigla na área do aluno e no e-mail. A data do edital (a do ato, ou a
        # da publicação) é o que o próprio documento usa para se identificar e distingue os editais da mesma instituição.
        dia = D(val(c.get("data_ato")) or val(c.get("data_publicacao")))
        if dia:
            return f"{sig} (edital de {dia:%d/%m/%Y})"
    return f"{sig} {ed}" if ed else sig


def link(c):
    u = val(c.get("url_oficial"))
    if not u:
        # sem url_oficial na extração (UNILAB 14: "Confira em site da instituição."), o endereço do edital
        tri = c.get("_triagem") or []
        u = next((x.get("url") for x in tri if x.get("tipo") == "edital_abertura" and x.get("url")
                  and (x.get("pertence") or {}).get("valor") != "nao"), None)
    if u and not u.startswith("http"):
        u = "https://" + u
    return u or "site da instituição"


def fuso(c):
    """UF fora do horário de Brasília, pela cidade_uf da extração ou pela sigla da instituição."""
    cid = val(c.get("cidade_uf")) or ""
    m = re.search(r"(?:^|[\s/,-])(MT|MS|RO|RR|AM|AC)\s*$", str(cid))
    uf = m.group(1) if m else FUSO_SIGLA.get(str(val(c.get("sigla")) or "").upper().strip())
    return uf if uf in FUSO_UF else None


# Conferência de 27/10/2026, IFMT 03: o aviso mandava conferir se os horários eram os locais ou os de Brasília,
# mas o edital já responde (item 1.7, horário de Cuiabá), e o extrator copia essa regra na descrição dos eventos.
HORA_LOCAL = re.compile(r"hor[áa]rio (?:oficial |local )?(?:de|da cidade de|da capital de) (?:Cuiab[áa]|Campo Grande|Porto Velho|Boa Vista"
                        r"|Manaus|Rio Branco|Mato Grosso|Rond[ôo]nia|Roraima|Amazonas|Acre)|hor[áa]rio local\b", re.I)
HORA_BRASILIA = re.compile(r"hor[áa]rio (?:oficial )?de Bras[íi]lia", re.I)


def referencia_horaria(c):
    """'local' ou 'brasilia' quando o texto copiado do edital diz qual horário vale, e só um deles; senão None."""
    textos = []
    for e in c.get("eventos") or []:
        textos.append(e.get("descricao_literal") or "")
        textos.append(str((e.get("fonte") or {}).get("trecho") or ""))
    t = " ".join(textos)
    loc, bra = bool(HORA_LOCAL.search(t)), bool(HORA_BRASILIA.search(t))
    return "local" if loc and not bra else "brasilia" if bra and not loc else None


def nota_fuso(c, onde="acima"):
    """Lembrete de fuso para instituição fora do horário de Brasília, ou None. A mesma frase vai na mensagem de
    datas e na página de datas da área do aluno (exportar_area.py)."""
    uf = fuso(c)
    if not uf:
        return None
    ref = referencia_horaria(c)
    if ref == "local":
        return f"Atenção ao horário: pelo edital, os horários {onde} são os de {FUSO_UF[uf]}, onde o relógio marca {FUSO_DIF[uf]} que o de Brasília."
    if ref == "brasilia":
        return f"Atenção ao horário: pelo edital, os horários {onde} são os de Brasília; em {FUSO_UF[uf]} o relógio marca {FUSO_DIF[uf]}."
    return (f"Atenção ao horário: a instituição fica em {FUSO_UF[uf]}, onde o relógio marca {FUSO_DIF[uf]} que o de Brasília. "
            f"Confira no edital se os horários {onde} são os locais ou os de Brasília.")


def situacao(c):
    """('ativo'|'suspenso'|'cancelado', áreas fora: canceladas ou suspensas).

    Suspensão e retomada com escopo de áreas valem só para essas áreas, como o cancelamento com escopo
    (decisão de 28/10/2026, UFBA 06: a suspensão da Área 18 não pode calar as outras áreas). A área
    suspensa sai dos avisos de data até uma retomada posterior; o aviso da própria suspensão vai a ela."""
    marcos, canceladas = [], set()
    por_area = collections.defaultdict(list)
    for e in c["eventos"]:
        if e["estado"] != "vigente":
            continue
        t = e["tipo_evento"]
        if t in ("suspensao", "retomada"):
            _, i, _, _ = intervalo(e["data"])
            if e["escopo"] == "geral":
                marcos.append((i or dt.date.min, t))
            else:
                for a in e["escopo"]:
                    por_area[a].append((i or dt.date.min, t))
        if t == "cancelamento":
            if e["escopo"] == "geral":
                return "cancelado", set()
            canceladas.update(e["escopo"])
    for a, m in por_area.items():
        m.sort()
        if m[-1][1] == "suspensao":
            canceladas.add(a)
    marcos.sort()
    if marcos and marcos[-1][1] == "suspensao":
        return "suspenso", canceladas
    return "ativo", canceladas


def docs_triados(c):
    return {x["caminho"]: x.get("sha256") for x in c["_triagem"]}


# ---------------------------------------------------------------- núcleo

JANELA_RECENTE = 7  # dias: documento publicado há mais que isso é acervo absorvido, não notícia


def ler_registro(vigia):
    reg = os.path.join(vigia, "_vigia", "registro.json")
    out = {}
    if os.path.exists(reg):
        for v in json.load(open(reg)).get("docs", {}).values():
            if v.get("caminho"):
                out[v["caminho"]] = v
    return out


def recente(cam, triagem, registro, hoje):
    """Documento publicado (ou visto pelo vigia fora do acervo) há no máximo JANELA_RECENTE dias."""
    pub = D(val((triagem.get(cam) or {}).get("data_publicacao")))
    lim = hoje - dt.timedelta(days=JANELA_RECENTE)
    if pub:
        return pub >= lim
    r = registro.get(cam) or {}
    visto = D(r.get("alterado_em") or r.get("primeira_vez"))
    return bool(visto and visto >= lim and r.get("origem") != "acervo")


# Cartão de documento do portal (UFERSA 030, conferência de 01/11/2026): "📁 Anexo II - Cronograma Provisório de
# Atividades OUTRO Cronograma provisório das atividades do concurso. 20/09/2026 Abrir". O texto do link junta o ícone,
# o título, o tipo em maiúsculas, a descrição, a data do cartão e o botão "Abrir"; o título é só o que vem antes do tipo.
CARTAO = re.compile(r"^[^\w(]*\s*(?P<titulo>.+?)\s+(?P<tipo>OUTRO|EDITAL|EDITAIS|RESULTADO|CONVOCA[ÇC][ÃA]O|RETIFICA[ÇC][ÃA]O|CRONOGRAMA"
                    r"|HOMOLOGA[ÇC][ÃA]O|PORTARIA|ANEXO|AVISO|COMUNICADO|ERRATA|LISTA|BANCA)\s+.*?\d{2}/\d{2}/\d{4}\s+Abri?r?\W*$")


def titulo_do_cartao(t):
    m = CARTAO.match(t or "")
    if not m or len(m.group("titulo")) < 8:
        return t
    return m.group("titulo").strip(" -")


def limpa_titulo(t, pub=None):
    """Título legível para o candidato: tira o texto cru do link e os prefixos do acervo."""
    t = re.sub(r"\s+", " ", t or "").strip()
    t = titulo_do_cartao(t)
    t = re.sub(r"^Fazer download deste arquivo \((.*)\)$", r"\1", t)
    t = re.sub(r"\s*\bdownload\b\.?(?=\s*/|\s*$)", "", t, flags=re.I)  # botão do portal colado ao texto (USP FM 152)
    t = re.sub(r"^\d{1,3}\s*-\s*", "", t)
    t = re.sub(r"\s*\((?:texto da página|arquivo do Google Drive[^)]*|n[ãa]o foi poss[íi]vel[^)]*)\)", "", t, flags=re.I)
    # nota técnica do vigia no meio do parêntese (IFMT 03: "(edital consolidado e retificadores; nao foi possivel abrir por robots.txt)")
    t = re.sub(r"\s*[;,]\s*n[ãa]o foi poss[íi]vel[^)]*", "", t, flags=re.I)
    t = re.sub(r"\s*\([^)]*robots\.txt[^)]*\)", "", t, flags=re.I)
    t = re.sub(r"\.(pdf|docx?|odt|xlsx?)(?=\s|\)|$)", "", t, flags=re.I)  # inclusive no meio: "para cliente.xlsx - Resultado"
    t = re.sub(r"(?<=[A-Za-zÀ-ÿ])\s*\(\d{1,2}\)$", "", t)  # cópia do navegador: "Publicação (1)"
    t = t.replace("_", " ").strip(" .")
    if pub and re.search(r"\bde hoje\b", t, re.I):
        t = re.sub(r"\bde hoje\b", f"de {pub.strftime('%d/%m/%Y')}", t, flags=re.I)
    return t or "documento"


# Texto de link que não diz que documento é (UFRGS 08: "PDF (divulgado em 13/10/2026 às 07:05)").
# UFMA 400, conferência de 23/12/2026: "Link para o Diário Oficial da União" era o título de cinco retificações diferentes.
GENERICO = re.compile(r"^(pdf|arquivo|anexo|download|baixar|clique aqui|link|documento|acesse|ver|aqui"
                      r"|link (?:para o|do) (?:di[áa]rio oficial(?: da uni[ãa]o)?|dou))\W*$", re.I)
# Link que só diz a fase do resultado, sem a etapa (UFERSA 030, conferência de 22/12/2026: "Resultado preliminar (PDF)" em dois
# documentos só de cota, que iam a todos porque o título não dizia de que tratavam).
SO_FASE = re.compile(r"^resultados?(\s+(preliminar|parcial|provis[óo]rio|definitivo|final))?\W*$", re.I)
# Link cujo texto é o próprio endereço (UNIFESP 365 e outros: "https://www.google.com/url?q=https").
ENDERECO = re.compile(r"^https?://\S*$", re.I)
SO_NUMERO = re.compile(r"^[\d\s().,/-]*$")
# Nome de arquivo que é só código gerado (UFC 48: "0b9bdfbc-963e-4fb9-98f4-314359abab74.pdf").
NOME_ILEGIVEL = re.compile(r"^[0-9a-f]{8}[ -][0-9a-f]{4}[ -][0-9a-f]{4}", re.I)


def titulo_do_arquivo(cam):
    """Nome do arquivo legível: 'SEI_UFRGS-8178955-Resultado-da-2a-fase.pdf' -> 'SEI UFRGS 8178955 Resultado da 2a fase'."""
    b = re.sub(r"\.(pdf|docx?|odt|xlsx?|html?)$", "", os.path.basename(cam or ""), flags=re.I)
    if " " not in b:
        b = re.sub(r"[_-]+", " ", b)
    b = b.replace("_", " ").strip()
    b = re.sub(r"\s+(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{8}$", "", b, flags=re.I)  # sufixo aleatório do vigia: "edital-994f60f6"
    b = re.sub(r"^([A-Za-zÀ-ÿ]+)(\d+)$", r"\1 \2", b)  # "anexo1" -> "anexo 1"
    return b[0].upper() + b[1:] if b else "documento"


def titulo_doc(cam, triagem, registro, outros=(), mesmo_texto_em_outros_arquivos=0):
    """outros: textos de link dos demais documentos do concurso. Texto que contém o de outro link é a
    concatenação de vários links da página (UERJ 244 e 255: 'Edital Errata Modelo de declaração ...').
    mesmo_texto_em_outros_arquivos: quantos documentos de conteúdo diferente têm este mesmo texto de link."""
    t = (registro.get(cam) or {}).get("texto")
    pub = D(val((triagem.get(cam) or {}).get("data_publicacao"))) or D((registro.get(cam) or {}).get("primeira_vez"))
    if t:
        sem_par = re.sub(r"\s*\([^)]*\)", "", t).strip()
        # dois ou mais: "Novo - Enfermagem no Cuidado..." contém o texto de outro link e não é concatenação
        concatenado = len({o for o in outros if o and len(o) >= 15 and o != t and o in t}) >= 2
        sem_sentido = bool(GENERICO.match(sem_par or "pdf") or ENDERECO.match(sem_par))
        # o mesmo texto em três ou mais arquivos diferentes é o título da página, e não o do documento
        # (UERJ 213: bloco de links do edital e dos anexos; UFMG 1638: "Processo seletivo: ...")
        compartilhado = len(t) >= 60 and mesmo_texto_em_outros_arquivos >= 2
        # texto do link que diz "edital de abertura" num documento que não é o edital (UFMG 1638, conferência de
        # 27/10/2026: o Edital 2261/2026, de convocação, saía como "Fonte: Edital de Abertura do Concurso")
        tri = triagem.get(cam) or {}
        abertura_falsa = bool(re.search(r"\bedital de abertura\b", sem_par, re.I)) and tri.get("tipo") not in (
            None, "edital_abertura", "edital_consolidado") and bool(val(tri.get("numero_literal")))
        if abertura_falsa:
            t = val(tri["numero_literal"])
        elif SO_FASE.match(sem_par) and len(val(tri.get("numero_literal")) or "") > len(sem_par) \
                and re.search(r"resultado", val(tri["numero_literal"]), re.I):
            t = val(tri["numero_literal"])
        elif concatenado or sem_sentido or compartilhado:
            nome = val((triagem.get(cam) or {}).get("numero_literal")) or titulo_do_arquivo(cam)
            # nome de arquivo ilegível (UFC 48: código aleatório): o texto repetido do link ainda diz mais
            if not (compartilhado and not concatenado and not sem_sentido and NOME_ILEGIVEL.match(nome)):
                par = re.search(r"\((divulgad[oa][^)]*|publicad[oa][^)]*)\)", t) if not concatenado else None
                t = nome + (f" ({par.group(1)})" if par else "")
    if not t:
        t = val((triagem.get(cam) or {}).get("numero_literal")) or os.path.basename(cam)
    r = limpa_titulo(t, pub)
    # o cartão do portal guarda o título e a data da primeira versão; o arquivo retificado diz que é a retificada
    if t and CARTAO.match(re.sub(r"\s+", " ", t).strip()) and re.search(r"retificad", os.path.basename(cam), re.I) \
            and not re.search(r"retificad", r, re.I):
        r += " (retificado)"
    # só número não diz que documento é (IFSULDEMINAS 188: "188 (1).pdf", o gabarito preliminar)
    if SO_NUMERO.match(r) and val((triagem.get(cam) or {}).get("numero_literal")):
        r = limpa_titulo(val(triagem[cam]["numero_literal"]), pub)
    return r


# Versão posterior do mesmo documento (IFMT 03, conferência de 01/11/2026): "cronograma-da-prova-de-desempenho-didatico"
# de 09/10 e "cronograma-da-prova-de-desempenho-didatico-apos-recursos" de 14/10. O nome do arquivo novo é o do antigo
# mais um sufixo de versão, e a publicação é posterior.
SUFIXO_VERSAO = re.compile(r"^[-_ ]+(?:ap[oó]s|retificad|atualizad|consolidad|vers[aã]o|nov[oa]\b|corrigid|republicad)", re.I)


def superados(triagem):
    """{caminho do documento: caminho da versão posterior mais recente}, pelo nome do arquivo e pela data de publicação."""
    def stem(p):
        return re.sub(r"\.(pdf|docx?|odt|xlsx?|html?)$", "", os.path.basename(p), flags=re.I)
    pubs = {p: D(val(x.get("data_publicacao"))) for p, x in triagem.items()}
    out = {}
    for a_, pa in pubs.items():
        sa = stem(a_)
        if len(sa) < 15 or not pa:
            continue
        novas = [(pb, b) for b, pb in pubs.items() if b != a_ and pb and pb > pa and stem(b).startswith(sa)
                 and SUFIXO_VERSAO.match(stem(b)[len(sa):]) and (triagem[b].get("pertence") or {}).get("valor") != "nao"]
        if novas:
            out[a_] = max(novas)[1]
    return out


def executar(vigia, hoje, anterior):
    concursos = ler_concursos(vigia)
    registro = ler_registro(vigia)
    base = anterior is None
    ant = anterior or {"concursos": {}}
    estado = {"gerado_em": hoje.isoformat(), "concursos": {}}
    # Dias de gatilho cobertos por esta execução: de um dia depois da anterior até hoje (máx. 7).
    # Sem isso, o aviso que cairia num sábado sem rodada se perde (UFERSA, pagamento até 12/10).
    ult = D(ant.get("gerado_em")) if not base else None
    cobertos = {hoje - dt.timedelta(days=k) for k in range(0, min(7, (hoje - ult).days) if ult and ult < hoje else 1)}
    registro_por_conc = collections.defaultdict(list)
    for v in registro.values():
        for s_ in (v.get("concursos") or {}):
            registro_por_conc[s_].append(v)
    agenda, avisos, rel = [], collections.defaultdict(list), collections.defaultdict(list)
    # avisos[(slug, area|None)] -> itens; area None = vale para todas as áreas

    for slug, c in concursos.items():
        nome, sit_canc = nome_concurso(c), situacao(c)
        sit, canceladas = sit_canc
        nomes_area = areas(c)
        lot = lotacoes(c)
        for e in c["eventos"]:
            if isinstance(e.get("escopo"), list) and any(lot.get(x) for x in e["escopo"]):
                e["_lotacao"] = sorted({lot[x] for x in e["escopo"] if lot.get(x)})
        marcar_conflitos(c)
        marcar_sem_horario(c["eventos"])
        triados = docs_triados(c)
        triagem = {x["caminho"]: x for x in c["_triagem"]}
        a = ant["concursos"].get(slug)
        lidos_agora = set() if (base or a is None) else {
            p for p, sha in triados.items() if a["docs"].get(p) != sha}
        novos = {p for p in lidos_agora if recente(p, triagem, registro, hoje)}
        if lidos_agora - novos:
            rel["acervo"].append(f"{nome}: {len(lidos_agora - novos)} documento(s) antigo(s) lido(s) hoje pelo extrator; não viram notícia.")
        textos = {p: (registro.get(p) or {}).get("texto") for p in triados}
        c["_titulos"] = {p: titulo_doc(p, triagem, registro, [t for q, t in textos.items() if q != p],
                                       sum(1 for q, t in textos.items() if q != p and t and t == textos[p] and triados[q] != triados[p]))
                         for p in triados}
        c["_superado_por"] = superados(triagem)
        if a is None and not base:
            rel["concurso_novo"].append(slug)

        # Documento que pode mudar datas, visto pelo vigia (inclusive hoje) e ainda não lido pelo
        # extrator: os alertas agendados do concurso ficam retidos (UFVJM 101, Edital 102 de 08/10).
        pendentes_leitura = [v for v in registro_por_conc.get(slug, []) if v.get("status") == "enviado"
                             and v.get("tipo_provavel") in ("retificacao", "cronograma", "edital_complementar")
                             and v.get("caminho") and v["caminho"] not in triados]
        # Retenção por área: se todos os documentos pendentes citam áreas pelo nome, só essas ficam retidas
        # (UFBA 06, 20/10: a retificação de Perspectivas Indígenas nas Artes reteve a defesa de hoje da área 02).
        # Basta um documento sem área reconhecível para a retenção valer para o concurso todo, como antes.
        retidas = None
        if pendentes_leitura:
            por_doc = [areas_do_documento(limpa_titulo(v.get("texto")), nomes_area) for v in pendentes_leitura]
            if all(por_doc):
                retidas = set().union(*por_doc)
        if pendentes_leitura and sit == "ativo":
            onde = f" (áreas {', '.join(sorted(retidas))})" if retidas else ""
            rel["retido"].append(f"{nome}: alertas agendados retidos{onde} até o extrator ler {len(pendentes_leitura)} documento(s) que podem mudar datas: " + "; ".join(limpa_titulo(v.get("texto"))[:70] for v in pendentes_leitura[:3]) + ("..." if len(pendentes_leitura) > 3 else "") + ".")
        # Conferência de 09/11/2026, UNILAB 14, áreas 06 e 09: o concurso ficou retido em 08/11 (cronograma de outra área
        # sem leitura, com o conversor parado) e a véspera do sorteio de 09/11 e da prova didática de 10/11 se perdeu,
        # porque a rodada seguinte só cobre os próprios dias de gatilho. Os dias de gatilho de uma rodada retida ficam no
        # estado e são recuperados na primeira rodada sem retenção, para os eventos que ainda estão por vir; com retenção
        # só de algumas áreas, a recuperação vale só para elas (as outras já receberam os avisos).
        ret_ant = (((a or {}).get("_meta") or {}).get("retido") or {}) if not base else {}
        rec_dias = {x for x in (D(s_) for s_ in ret_ant.get("dias") or []) if x and x not in cobertos and 0 < (hoje - x).days <= 7}
        rec_areas = None if ret_ant.get("areas") is None else set(ret_ant["areas"])
        ev_por_id = {e.get("id"): e for e in c["eventos"]}

        edital = next((x["caminho"] for x in c["_triagem"] if x.get("tipo") == "edital_abertura"
                       and (x.get("pertence") or {}).get("valor") != "nao"), None)
        ev_estado = {}
        tem_res_final = tem_resultado_final(c["eventos"])

        # prazo relativo com âncora datada: a conta do edital vira data (conferência de 27/10/2026)
        marcar_hora_original(c["eventos"])
        derivados, cobre = resolver_relativas(c["eventos"], nomes_area, hoje)
        c["eventos"] = c["eventos"] + derivados
        sombra = sombras(c["eventos"])
        for e in c["eventos"]:
            x = cobre.get(id(e))
            if not x:
                continue
            if "*" in x or (e["escopo"] == "geral" and x >= set(nomes_area)) or (e["escopo"] != "geral" and x >= set(e["escopo"])):
                e["_resolvido"] = True  # todas as áreas têm a data calculada: o relativo fica só na agenda
            else:
                sombra[id(e)] = sombra.get(id(e), set()) | x
        sem_vaga = set()

        def destinos(escopo, ev=None):
            fora = sombra.get(id(ev), set()) if ev is not None else set()
            if escopo == "geral":
                if not fora:
                    return [None]
                if not fora <= set(nomes_area):
                    # o escopo do evento estreito não bate com os códigos das vagas: sem saber quais são as
                    # outras áreas, o geral vai a todas, como antes, e o caso vai ao relatório
                    if id(ev) not in sem_vaga:
                        sem_vaga.add(id(ev))
                        rel["escopo_sem_vaga"].append(f"{nome}: {nome_evento(ev)} tem evento próprio para {', '.join(sorted(fora - set(nomes_area)))}, que não está entre as áreas das vagas; o aviso geral vai a todas as áreas.")
                    return [None]
                return [x for x in nomes_area if x not in fora and x not in canceladas]
            return [x for x in escopo if x not in canceladas and x not in fora]

        # mudanças por retificação vindas de documento novo
        alteradas = set()
        for alt in c.get("alteracoes") or []:
            cam = (alt.get("documento") or {}).get("caminho")
            if cam not in novos:
                continue
            ea = alt.get("evento_afetado") or {}
            if not ea or not isinstance(alt.get("valor_novo"), dict) or "forma" not in alt["valor_novo"]:
                continue
            alteradas.add(json.dumps([ea.get("tipo_evento"), ea.get("etapa_ref"), ea.get("escopo"),
                                      chave_data(alt.get("valor_novo"))], ensure_ascii=False))
            _f, _i, _j, _h = intervalo(alt.get("valor_novo"))
            if _f in ("fixa", "janela") and (_j or _i) and (_j or _i) < hoje:
                continue  # UFERSA 030, 20/10: "pagamento era até 12/10, agora é até 13/10" depois de 13/10 é só ruído
            pseudo = ev_por_id.get(ea.get("evento_id")) or {"tipo_evento": ea.get("tipo_evento") or "evento",
                                                              "etapa_ref": ea.get("etapa_ref"), "fase": None}
            pseudo = evento_vigente_da_retificacao(c["eventos"], pseudo, cam, alt.get("valor_novo"), ea.get("escopo"))
            if not pseudo.get("descricao_literal") and literal_da_alteracao(alt):
                pseudo = dict(pseudo, descricao_literal=literal_da_alteracao(alt))
            if interno_da_comissao(pseudo):
                continue
            item = {"tipo": "mudanca", "doc": cam,
                    "texto": (f"{rotulo(pseudo)}: era {texto_data(alt.get('valor_anterior'), hoje, pseudo.get('tipo_evento'))}, agora é {texto_data(alt.get('valor_novo'), hoje, pseudo.get('tipo_evento'))}"
                              if intervalo(alt.get("valor_anterior"))[1] else
                              f"{rotulo(pseudo)}: {texto_data(alt.get('valor_novo'), hoje, pseudo.get('tipo_evento'))}"),
                    "fonte": alt.get("fonte") or {}}
            if _f in ("fixa", "janela") and _i:
                # a data nova da retificação também é âncora do complemento (conferência de 30/10/2026, ver completar)
                item.update(data_ev=_i, na_janela=(_i - hoje).days <= maior_antecedencia(dict(pseudo, data=alt["valor_novo"])))
                if any(pseudo is x for x in c["eventos"]):
                    item["ev"] = id(pseudo)
            if so_cota(pseudo):
                item["so_cota"] = True
            for d in destinos(ea.get("escopo") or "geral"):
                avisos[(slug, d)].append(item)

        ordem = {id(e): n for n, e in enumerate(c["eventos"])}
        for e in c["eventos"]:
            if e["estado"] != "vigente":
                continue
            f, i, j, h = intervalo(e["data"])
            fonte = dict(e.get("fonte") or {})
            if not fonte.get("documento"):
                fonte["documento"] = edital
            k = chave_evento(e) + "|" + str(fonte.get("documento")) + "|" + str(fonte.get("item")) + ("|conta" if e.get("_derivado_de") else "")
            ev_estado[k] = {"data": chave_data(e["data"]), "doc": fonte.get("documento"),
                            "texto": texto_data(e["data"], hoje), "ref": (j or i).isoformat() if (j or i) else None}
            if e.get("_derivado_de") and ((a or {}).get("eventos") or {}).get(k, {}).get("calc_avisado") \
                    and (a["eventos"][k].get("data") == ev_estado[k]["data"]):
                ev_estado[k]["calc_avisado"] = True  # a mesma data calculada já foi avisada
            agenda.append({"concurso": slug, "nome": nome, "situacao": sit, "evento_id": e.get("id"),
                           "tipo_evento": e["tipo_evento"], "etapa": e.get("etapa_ref"), "fase": e.get("fase"),
                           "escopo": e["escopo"], "descricao": e.get("descricao_literal"), "forma": f,
                           "inicio": i.isoformat() if i else None, "fim": j.isoformat() if j else None,
                           "hora": h, "data_texto": texto_data(e["data"], hoje, e["tipo_evento"]),
                           "documento": fonte.get("documento"), "item": fonte.get("item"), "pagina": fonte.get("pagina"),
                           "publico": "interno" if interno_da_comissao(e) else "cota" if so_cota(e) else "todos",
                           **({"calculado": e["_conta"]} if e.get("_conta") else {})})

            # correção do extrator: data mudou e o documento já era conhecido
            velho = a["eventos"].get(k) if a else None
            if velho and velho["data"] != ev_estado[k]["data"] and fonte.get("documento") not in novos:
                refs = [x for x in (velho.get("ref"), ev_estado[k]["ref"]) if x]
                if refs and max(refs) >= hoje.isoformat():  # só data de calendário que ainda importa
                    rel["correcao_extrator"].append(f"{nome}: {nome_evento(e)} mudou de {velho.get('texto', velho['data'])} para {ev_estado[k]['texto']} sem documento novo ({os.path.basename(fonte.get('documento') or '?')}, item {fonte.get('item')}).")

            if sit != "ativo" or e["tipo_evento"] in ("suspensao", "retomada", "cancelamento") or e.get("_resolvido"):
                continue
            dest = destinos(e["escopo"], e)
            if not dest or interno_da_comissao(e):
                continue

            # data que surgiu num documento novo
            if fonte.get("documento") in novos:
                futura = (f in ("fixa", "janela") and (j or i) and (j or i) >= hoje) or f in ("relativa", "condicionada")
                hfim = h if f == "fixa" else ((e["data"].get("fim") or {}).get("hora") if f == "janela" else None)
                if futura and f in ("fixa", "janela") and (j or i) == hoje and hfim and hfim[:5] < "13:00":
                    futura = False  # UFBA: "resultado final 08/10 às 08:30" anunciado à tarde, já ocorrido
                kk = json.dumps([e["tipo_evento"], e.get("etapa_ref"), e["escopo"], chave_data(e["data"])], ensure_ascii=False)
                if futura and kk not in alteradas and not NAO_PUBLICA.search(e.get("descricao_literal") or ""):
                    item = {"tipo": "data_nova", "doc": fonte["documento"],
                            "texto": f"{rotulo(e)}: {texto_ev(e, hoje)}", "fonte": fonte}
                    if f in ("fixa", "janela") and i:
                        # âncora do complemento (conferência de 30/10/2026, ver completar)
                        item.update(ev=id(e), data_ev=i, na_janela=(i - hoje).days <= maior_antecedencia(e))
                    if so_cota(e):
                        item["so_cota"] = True
                    for d in dest:
                        avisos[(slug, d)].append(doc_da_area(item, d, novos, triagem))

            # alerta agendado
            regra, periodo = regra_agendada(e, c["eventos"], tem_res_final)
            if not regra or (pendentes_leitura and retidas is None):
                continue
            if retidas:
                dest = [x for x in (nomes_area if dest == [None] else dest) if x not in retidas and x not in canceladas]
                if not dest:
                    continue
            disparou, feitos, abertura = False, set(), None
            for marco, ants in regra:
                ref = i if marco == "ini" else j
                if not ref:
                    continue
                for n in ants:
                    # Conferência de 30/10/2026, IFSULDEMINAS 188: o aviso do dia de um compromisso de sábado se perdia, porque
                    # sábado não tem rodada e a de domingo não avisa o que já passou. O de compromisso (critico) sai na sexta,
                    # como véspera; o de resultado continua só com o aviso de dois dias (decisão de 22/10/2026).
                    vespera = n == 0 and ref.weekday() in SEM_RODADA and critico(e)
                    gatilho = ref - dt.timedelta(days=n + (1 if vespera else 0))
                    normal = gatilho in cobertos
                    alvo = dest
                    if not normal and gatilho in rec_dias:  # gatilho de rodada retida (ver rec_dias)
                        alvo = dest if rec_areas is None else \
                            [x for x in (nomes_area if dest == [None] else dest) if x in rec_areas and x not in canceladas]
                    elif not normal:
                        alvo = []
                    if alvo and ref >= hoje and (n > 0 or ref == hoje or vespera) and (marco, ref) not in feitos:
                        feitos.add((marco, ref))
                        disparou = True
                        if marco == "fim" and abertura is not None and janela_por_abrir(e, marco, hoje):
                            # Conferência de 28/12/2026, UFMS 137: o recurso de 28 e 29/12 saía em duas linhas, "de 28/12 a
                            # 29/12 (é hoje)" e "29/12: último dia (é amanhã)", e parecia dois prazos. A abertura e o fim da
                            # mesma janela que disparam no mesmo dia ficam numa linha só, a da abertura, com as duas contagens.
                            t = abertura["texto"]
                            k_ = t.rfind(f"({falta(i, hoje)})")
                            if k_ >= 0:
                                abertura["texto"] = t[:k_] + f"({abre_e_termina(i, j, hoje)})"
                                continue
                        item = item_agendado(e, marco, ref, hoje, fonte, periodo)
                        item["ordem"] = ordem[id(e)]
                        if marco == "ini" and f == "janela" and i != j and alvo == dest:
                            abertura = item
                        for d in alvo:
                            avisos[(slug, d)].append(item)
                            for cpn in companheiros(e, c["eventos"], d, hoje):
                                if periodo and intervalo(cpn["data"])[0] not in ("fixa", "janela"):
                                    continue  # sorteio sem data não vai com o período: pode já ter ocorrido (IFMG 1077: junto da prova objetiva)
                                _, ci2, _, ch2 = intervalo(cpn["data"])
                                calc = None if ci2 else hora_do_sorteio(cpn, e, c["eventos"])
                                if calc:
                                    qd = texto_ev(cpn, hoje).rstrip(" .")
                                    avisos[(slug, d)].append({"tipo": "agendado", "data": ref, "hora": calc[0],
                                        "ev": id(cpn), "ordem": ordem.get(id(cpn), 0),
                                        "texto": f"{fmt(ref)}, às {calc[0]}: {sem_tempo_repetido(rotulo(cpn), qd)}, {qd}, que é às {calc[1]} ({falta(ref, hoje)})",
                                        "fonte": dict(cpn.get("fonte") or {}, documento=(cpn.get("fonte") or {}).get("documento") or edital)})
                                    continue
                                srd = None if ci2 else sorteio_relativo_datado(cpn, e, c["eventos"], d)
                                if srd and srd[0] >= hoje:
                                    firme = srd[2]
                                    avisos[(slug, d)].append({"tipo": "agendado", "data": srd[0] if firme else ref, "hora": (srd[1] or "") if firme else "",
                                        **({} if firme else {"antes": True, "ref_ev": id(e)}),
                                        "ev": id(cpn), "ordem": ordem.get(id(cpn), 0),
                                        "texto": linha_do_sorteio_relativo(cpn, e, srd, hoje),
                                        "fonte": dict(cpn.get("fonte") or {}, documento=(cpn.get("fonte") or {}).get("documento") or edital)})
                                    continue
                                quando = f" ({falta(ci2, hoje)})" if ci2 else f" (antes de: {corta(rotulo(e), 70)})"
                                avisos[(slug, d)].append({"tipo": "agendado", "data": ci2 or ref, "hora": ch2 or "", "antes": not ci2,
                                    **({} if ci2 else {"ref_ev": id(e)}),
                                    **({"fim_hoje": fim_no_dia(cpn["data"], hoje)} if ci2 == hoje else {}),
                                    "ev": id(cpn), "ordem": ordem.get(id(cpn), 0),
                                    "texto": f"{linha_com_data(texto_ev(cpn, hoje), sem_tempo_repetido(rotulo(cpn), texto_ev(cpn, hoje)))}{notas_do_documento(cpn) if ci2 else ''}{quando}",
                                    "fonte": dict(cpn.get("fonte") or {}, documento=(cpn.get("fonte") or {}).get("documento") or edital)})
            # Data calculada que aparece pela primeira vez depois de passados os gatilhos (a âncora foi datada tarde, ou a
            # conta é nova): avisa já, uma vez, se ainda está dentro da maior antecedência da regra (UFRGS 09, Lotação 07,
            # título e resumo até 30/10/2026, que só ganhou data em 28/10).
            ja_avisado = bool(ev_estado[k].get("calc_avisado"))
            if disparou and e.get("_derivado_de"):
                ev_estado[k]["calc_avisado"] = True
            elif e.get("_derivado_de") and not base and a is not None and not ja_avisado:
                marco, ants = regra[-1]
                ref = i if marco == "ini" else j
                if ref and ref >= hoje and (ref - hoje).days <= max(ants) and not (ref == hoje and h and h[:5] < "13:00"):
                    item = item_agendado(e, marco, ref, hoje, fonte, periodo)
                    item["ordem"] = ordem[id(e)]
                    ev_estado[k]["calc_avisado"] = True
                    for d in dest:
                        avisos[(slug, d)].append(item)

        # documentos novos sem data mas que valem aviso, e pendências resolvidas por eles
        for cam in sorted(novos):
            t = triagem.get(cam) or {}
            if (t.get("pertence") or {}).get("valor") == "nao":
                continue
            esc = (t.get("escopo") or {}).get("valor") or "geral"
            frase = DOC_AVISO.get(t.get("tipo"))
            titulo = f"{c['_titulos'].get(cam) or ''} {os.path.basename(cam)}"
            qual, doc_cota, quais = None, False, []
            # Conferência de 15/11/2026, UFRGS 09, área 07: a convocação para a caracterização da deficiência e a
            # retificação dela iam a quem não marcou cota ("Saiu uma convocação"). Documento cujos eventos vigentes são
            # todos "só cota" só interessa a quem marcou cota.
            evs_doc = [e for e in c["eventos"] if (e.get("fonte") or {}).get("documento") == cam]
            # a convocação nº 5 ficou só com eventos substituídos pela retificação; aí valem os do próprio documento
            evs_doc = [e for e in evs_doc if e["estado"] == "vigente"] or evs_doc
            if evs_doc and all(so_cota(e) for e in evs_doc):
                doc_cota = True
            elif not evs_doc and titulo_so_cota(titulo):
                doc_cota = True
            if frase and t.get("tipo") in ("cronograma", "retificacao_cronograma") and so_passado(c["eventos"], cam, hoje):
                # UFBA 06, conferência de 27/10/2026: cronogramas de Eletrotécnica, Química Analítica e Sociologia
                # publicados depois das provas; "saiu o cronograma" levava o candidato a procurar etapa que não existe
                frase = None
            if frase and t.get("tipo") == "sorteio" and sorteio_passado(c["eventos"], cam, t, titulo, hoje):
                # IFSULDEMINAS 188, conferência de 01/11/2026: o sorteio dos temas das provas de 31/10, publicado em 30/10,
                # chegava em 01/11 como "saiu o resultado de um sorteio", quando a prova dele já tinha acontecido
                frase = None
            if frase and t.get("tipo") in ("homologados_preliminar", "homologados_final") and VAGA_RESERVADA.search(titulo):
                # IFMG 607, conferência de 27/10/2026: a lista de inscritos da vaga especial para pessoas negras não é
                # "a lista final de inscrições homologadas", e só interessa a quem concorre pela reserva
                frase, doc_cota = "uma lista de inscritos para as vagas reservadas", True
            elif frase and t.get("tipo") in ("resultado_etapa", "resultado_final", "resultado_recursos", "homologacao_resultado",
                                            "homologados_preliminar", "homologados_final", "isencao_resultado", "sorteio"):
                # UFRGS 08, área 13: "Saiu o resultado de uma etapa" sem dizer qual; o evento do próprio documento diz
                # URCA 02, conferência de 29/10/2026: o documento tem um evento por área (sorteio de cada setor), e o
                # primeiro, da área 01, ia para todas; cada área recebe o do próprio escopo (ver qual_da_area abaixo).
                # UNILA 204, mesma conferência: o resultado da banca de cotas é procedimento_cotas.
                quais = [e for e in c["eventos"] if e["estado"] == "vigente" and (e.get("fonte") or {}).get("documento") == cam
                         and re.search(r"resultado|homologa|sorteio|procedimento_cotas", e["tipo_evento"])]
                qual = quais[0] if quais else None
                if qual is None and t.get("tipo") == "resultado_etapa":
                    # UNESPAR 023, conferência de 04/11/2026: o resultado preliminar da prova escrita chegou na data
                    # prevista do evento condicionado, sem evento novo, e a mensagem dizia "o resultado de uma etapa" sem
                    # dizer qual nem que o prazo de recurso já corre
                    frase, recursos_doc = resultado_pelo_titulo(c["eventos"], titulo, t, cam, frase, edital)
                    for d in destinos(esc):
                        for r in recursos_doc:
                            avisos[(slug, d)].append(r)
                # UNILA 204, conferência de 27/10/2026: a relação de classificados da área 03 é o resultado provisório
                # (nome do arquivo e evento preliminar do cronograma no mesmo dia), e saía como "o resultado final"
                if t.get("tipo") == "resultado_final" and (
                        PROVISORIO.search(titulo) or (qual is not None and qual.get("fase") == "preliminar")
                        or (qual is None and so_preliminar_no_dia(c["eventos"], D(val(t.get("data_publicacao"))), esc))):
                    frase = "o resultado provisório"
                if t.get("tipo") == "homologados_final" and any(e["tipo_evento"] == "recurso" and e["estado"] == "vigente"
                                                                for e in evs_doc):
                    # Conferência de 23/12/2026, UFRGS 11: os Editais HI abrem recurso no próprio texto, e "a lista final"
                    # fazia quem ficou de fora achar que não havia mais o que fazer
                    frase = "a lista de inscrições homologadas, da qual ainda cabe recurso"
            n_ret = anexo_de_retificacao(val(t.get("numero_literal")) or c["_titulos"].get(cam)) \
                if t.get("tipo") == "retificacao" and not evs_doc else None
            if frase and n_ret:
                # Conferência de 28/12/2026, UFMT 02: os Anexos III e V, republicados com o cabeçalho da Retificação nº 6 (DOU
                # de 24/12, já lida na véspera), saíam como "Saiu uma retificação do edital", e o segundo ficava só com o
                # título, porque a frase repetida é mostrada uma vez. O anexo republicado diz qual retificação o atualizou
                # e, quando ela já era conhecida, que não é retificação nova; os anexos do mesmo ato saem num bloco só.
                rx = re.compile(rf"retifica[çc][ãa]o\s+(?:n[ºo°.]*\s*)?0*{n_ret}\b", re.I)
                conhecida = any(q_ not in novos and rx.search(str(val(x_.get("numero_literal")) or "")) for q_, x_ in triagem.items())
                pub = D(val(t.get("data_publicacao")))
                cauda = f" pela Retificação nº {n_ret}" + (f", publicada em {pub:%d/%m/%Y}" if pub else "") \
                    + ("; não é uma retificação nova" if conhecida else "")
                item = {"tipo": "documento", "doc": cam, "grupo": f"anexos-da-retificacao-{n_ret}", "fonte": {"documento": cam},
                        "texto": "é a versão deste anexo atualizada" + cauda,
                        "texto_plural": "são as versões destes anexos atualizadas" + cauda}
                if doc_cota:
                    item["so_cota"] = True
                for d in destinos(esc):
                    avisos[(slug, d)].append(item)
                continue
            if frase:
                base_frase = frase
                for d, q in itens_doc_por_area(quais if qual is not None else [], destinos(esc), canceladas):
                    rot = None if q is None else sem_recurso_vencido(rotulo(q), q, hoje)
                    if rot and q["tipo_evento"] == "procedimento_cotas":
                        # UNILA 204: o literal do resultado da banca segue com o nome e a situação de cada candidato,
                        # que não vão à mensagem (a fila não leva dado pessoal)
                        rot = rot.split(": ")[0]
                    fr = base_frase if rot is None else f"{base_frase}: {rot}"
                    item = {"tipo": "documento", "doc": cam, "texto": f"saiu {fr}", "fonte": {"documento": cam}}
                    if doc_cota or (q is not None and so_cota(q)):
                        item["so_cota"] = True
                    avisos[(slug, d)].append(item)
                    if q is not None and q["tipo_evento"] == "resultado" and q.get("etapa_ref") and q.get("fase") != "final" \
                            and not doc_cota and not RESULTADO_SEM_RECURSO.search(q.get("descricao_literal") or ""):
                        # Conferência de 30/12/2026, UFVJM 101, área 101.2: resultado de etapa com evento próprio e a
                        # regra geral de recurso do edital fora da mensagem; quem lia só o aviso perdia o prazo
                        for r in recursos_do_resultado(c["eventos"], q["etapa_ref"], q.get("fase"), t, cam, edital, area=d, generico=True):
                            avisos[(slug, d)].append(r)
            for p in ([] if frase else c.get("pendencias") or []):
                if p["estado"] == "resolvida" and caminho_resolucao(p) == cam:
                    fr = next((v for pre, v in PEND_FRASE if p["campo"].startswith(pre)), None)
                    if fr:
                        item = {"tipo": "documento", "doc": cam, "texto": f"saiu {fr}", "fonte": {"documento": cam}}
                        for d in destinos(esc):
                            avisos[(slug, d)].append(item)

        # Com retenção só de algumas áreas, as outras também são completadas (conferência de 27/10/2026, UFBA 06:
        # as áreas 17, 18 e 37 retidas deixavam a área 19 sem a entrega do plano de aula no horário do sorteio).
        if sit == "ativo" and (not pendentes_leitura or retidas):
            completar(avisos, slug, c, hoje, destinos, ordem, edital, nomes_area, canceladas, retidas or set())

        # suspensão e retomada por documento novo
        for e in c["eventos"]:
            if e["estado"] == "vigente" and e["tipo_evento"] in ("suspensao", "retomada", "cancelamento") \
                    and (e.get("fonte") or {}).get("documento") in novos:
                verbo = {"suspensao": "foi suspenso", "retomada": "foi retomado", "cancelamento": "foi cancelado"}[e["tipo_evento"]]
                # o aviso vai exatamente ao escopo do evento; cancelamento de uma área não pode chegar às outras
                alvo = [None] if e["escopo"] == "geral" else list(e["escopo"])
                quem = "o concurso" if e["escopo"] == "geral" else "o concurso nesta área"
                for d in alvo:
                    avisos[(slug, d)].append({"tipo": "situacao", "doc": e["fonte"]["documento"],
                                              "texto": f"{quem} {verbo} ({texto_data(e['data'], hoje)})",
                                              "fonte": e["fonte"]})

        # pendência com prazo prometido vencido e ainda aberta
        # Data impossível (ano fora de hoje-1 a hoje+3) é erro de digitação do edital copiado
        # literalmente pelo extrator (UERJ 250 e 251: "27/10/1026"); vai para "possível erro no
        # edital", e não para a lista de vencidos (auditoria de 09/10/2026).
        abertas = [p for p in c.get("pendencias") or [] if p["tipo"] == "diferida" and p["estado"] == "aberta"
                   and (p.get("prazo_prometido") or {}).get("forma") == "fixa" and D(p["prazo_prometido"].get("data"))]
        impossiveis = [p for p in abertas if not (hoje.year - 1 <= D(p["prazo_prometido"]["data"]).year <= hoje.year + 3)]
        if impossiveis and sit == "ativo":
            for p in impossiveis:
                rel["inconsistencia"].append(f"{nome}: prazo prometido para {p['campo'].split('.')[0].split('[')[0]} com data impossível no edital ({p['prazo_prometido']['data']}); conferir o cronograma no PDF.")
        venc = [p for p in abertas if p not in impossiveis and D(p["prazo_prometido"]["data"]) < hoje - dt.timedelta(days=1)]
        if venc and sit == "ativo":
            campos = collections.Counter(p["campo"].split(".")[0].split("[")[0] for p in venc)
            mais_antigo = min(D(p["prazo_prometido"]["data"]) for p in venc)
            rel["pendencia_vencida"].append(f"{nome} ({slug}): {len(venc)} pendência(s) com prazo vencido desde {mais_antigo.strftime('%d/%m')} ({', '.join(f'{k} {v}' for k, v in campos.most_common(4))}).")

        # possível erro no edital: prova geral antes do fim das inscrições
        fim_insc = max((intervalo(e["data"])[2] for e in c["eventos"] if e["estado"] == "vigente"
                        and e["tipo_evento"] == "inscricao" and intervalo(e["data"])[2]), default=None)
        if fim_insc and sit == "ativo":
            for e in c["eventos"]:
                if e["estado"] == "vigente" and e["tipo_evento"] == "prova" and e["escopo"] == "geral":
                    ini = intervalo(e["data"])[1]
                    if ini and ini < fim_insc:
                        rel["inconsistencia"].append(f"{nome}: {nome_evento(e)} em {ini.strftime('%d/%m/%Y')} antes do fim das inscrições ({fim_insc.strftime('%d/%m/%Y')}).")

        estado["concursos"][slug] = {"docs": triados, "eventos": ev_estado}
        estado["concursos"][slug]["_meta"] = {"nome": nome, "situacao": sit}
        if pendentes_leitura and sit == "ativo":
            # dias de gatilho que esta rodada reteve, somados aos de rodadas retidas antes (ver rec_dias)
            dias = sorted({x.isoformat() for x in cobertos | rec_dias})
            areas_ret = None if (retidas is None or (ret_ant and rec_areas is None)) else sorted(set(retidas) | (rec_areas or set()))
            estado["concursos"][slug]["_meta"]["retido"] = {"dias": dias, "areas": areas_ret}
        c["_areas"] = nomes_area

    vigilancia(vigia, concursos, hoje, rel)
    return concursos, agenda, avisos, rel, estado, base


def vigilancia(vigia, concursos, hoje, rel):
    reg = os.path.join(vigia, "_vigia", "registro.json")
    if not os.path.exists(reg):
        rel["vigia"].append("registro do vigia não encontrado.")
        return
    docs = json.load(open(reg)).get("docs", {})
    pac_f = os.path.join(vigia, "extracoes", "pacotes.json")
    pacotes = json.load(open(pac_f)) if os.path.exists(pac_f) else {}
    sem_ext = collections.Counter()
    for v in docs.values():
        if v.get("status") != "enviado" or not v.get("caminho"):
            continue
        for slug in v.get("concursos", {}):
            membros = [m for m in pacotes.get(slug, [slug]) if m in concursos]
            if not membros:
                sem_ext[slug] += 1
                continue
            triado = any(concursos[m]["_triagem"] and docs_triados(concursos[m]).get(v["caminho"]) == v.get("sha256")
                         for m in membros)
            visto = D(v.get("alterado_em") or v.get("primeira_vez"))
            if not triado and v.get("tipo_provavel") in DOC_IMPORTANTE_VIGIA and visto and visto < hoje:
                rel["nao_triado"].append(f"{slug}: {v.get('tipo_provavel')} visto em {visto.strftime('%d/%m')} e ainda não lido pelo extrator: {v.get('texto','')[:90]}")
    for slug, n in sem_ext.most_common():
        rel["sem_extracao"].append(f"{slug}: {n} documento(s) no vigia, sem extração.")


# ---------------------------------------------------------------- saída

# Conferências de 03/11 e 04/11/2026 (UFRGS 09, UFMG 1638, UFBA 06, UFS 008, UERJ 2026/236): a rodada sai às 13h12, e o
# corte "o que é de hoje antes das 13:00 já passou" era aplicado só em alguns caminhos e pela hora de início. A janela
# que começou de manhã e termina à tarde ou amanhã (a prova didática da UFBA 06, de 04/11 11:00 a 05/11) caía, e o
# compromisso das 12:45 com presença obrigatória sumia enquanto o das 13:00, que dependia dele, ficava. Agora a regra é
# uma só, aplicada à mensagem pronta: um item de hoje passou quando termina (ou, sem fim, começa) antes das 13:00. Se a
# mensagem não tem nada mais de hoje ainda por vir, os itens que passaram saem; se tem, eles ficam, na ordem do dia, com
# "já passou" no lugar de "é hoje", para que a sequência do dia fique inteira e separada do que ainda vem.
CORTE_HOJE, HORA_RODADA = "13:00", "13:12"
JA_PASSOU = "(já passou: foi hoje, antes do envio desta mensagem)"


def passou_hoje(x, hoje):
    """Item de hoje que já terminou quando a rodada sai: a janela que termina até 13:12, ou, sem fim conhecido, o que
    começa antes das 13:00 (o que começa às 13:00, como a prova didática da UFMG 1638, pode estar em curso)."""
    if x.get("tipo") != "agendado" or x.get("antes") or x.get("data") != hoje:
        return False
    if x.get("fim_hoje"):
        return x["fim_hoje"][:5] <= HORA_RODADA
    h = x.get("hora")
    return bool(h) and h[:5] < CORTE_HOJE


def podar_hoje(itens, hoje):
    """Aplica a regra do corte de hoje (ver CORTE_HOJE) a uma mensagem."""
    passados = [x for x in itens if passou_hoje(x, hoje)]
    if not passados:
        return itens
    ainda_hoje = any(x.get("tipo") == "agendado" and not x.get("antes") and x.get("data") == hoje and not passou_hoje(x, hoje)
                     for x in itens)
    out = []
    for x in itens:
        if x in passados:
            if not ainda_hoje:
                continue
            if JA_PASSOU in x["texto"]:
                out.append(x)
                continue
            x = dict(x)
            t = x["texto"]
            k = t.rfind("(é hoje)")
            x["texto"] = t[:k] + JA_PASSOU + t[k + len("(é hoje)"):] if k >= 0 else f"{t} {JA_PASSOU}"
        out.append(x)
    return out


def resultado_pelo_titulo(eventos, titulo, t, cam, frase, edital=None):
    """Etapa e fase do resultado pelo título do documento, quando só uma etapa com resultado previsto casa com ele, e os
    recursos que o edital conta a partir da publicação desse resultado (UNESPAR 023, conferência de 04/11/2026).
    Devolve (frase, itens de documento com o prazo de recurso)."""
    nt = norma_titulo(titulo).lower()
    fase = "preliminar" if re.search(r"prelimin|provisori", nt) else "final" if re.search(r"\bfinal|definitiv", nt) else None
    vig = [e for e in eventos if e.get("estado") == "vigente" and e["tipo_evento"] == "resultado" and e.get("etapa_ref") in NOME_ETAPA]
    etapas = {e["etapa_ref"] for e in vig if norma_titulo(NOME_ETAPA[e["etapa_ref"]]).lower() in nt}
    if len(etapas) != 1:
        return frase, []
    etapa = etapas.pop()
    nova = f"o resultado {fase + ' ' if fase else ''}da {NOME_ETAPA[etapa]}" if NOME_ETAPA[etapa].startswith(("prova", "defesa", "entrevista")) \
        else f"o resultado {fase + ' ' if fase else ''}do {NOME_ETAPA[etapa]}"
    return nova, recursos_do_resultado(eventos, etapa, fase, t, cam, edital)


RESULTADO_SEM_RECURSO = re.compile(r"recurs|definitiv|p[óo]s[- ]recurs", re.I)


def recursos_do_resultado(eventos, etapa, fase, t, cam, edital=None, area=None, generico=False):
    """Itens "prazo de recurso" que o edital conta a partir da publicação do resultado de uma etapa.

    Conferência de 30/12/2026, UFVJM 101, área 101.2: o resultado da prova escrita saiu com evento próprio e sem o
    prazo, porque a regra do edital vale para qualquer resultado ("2 dias úteis ... da publicação do ato ou do resultado
    recorrido (resultado)") e a âncora não cita a etapa. Com generico, a âncora sem etapa também vale, desde que o
    recurso não seja de outra etapa nem só de cota; havendo regra própria da etapa, ela prevalece sobre a geral."""
    pub = D(val(t.get("data_publicacao")))
    achados = []
    for r in eventos:
        d = r.get("data") or {}
        if r.get("estado") != "vigente" or r["tipo_evento"] != "recurso" or d.get("forma") != "relativa" or d.get("sentido") != "apos":
            continue
        anc = ancora_de(d.get("evento_ancora"))
        if not anc or anc[1] != "resultado" or (anc[3] and fase and anc[3] != fase):
            continue
        if anc[2] != etapa and not (generico and anc[2] is None and r.get("etapa_ref") in (None, etapa)):
            continue
        if generico and (so_cota(r) or (area is not None and r.get("escopo") != "geral" and area not in (r.get("escopo") or []))
                         or (area is None and r.get("escopo") != "geral")):
            continue
        q, un = d.get("quantidade"), UNIDADE.get(d.get("unidade"), d.get("unidade"))
        if not isinstance(q, (int, float)):
            continue
        if q == 1:
            un = {"dias úteis": "dia útil", "dias": "dia", "horas": "hora"}.get(un, un)
        quando = f", em {fmt(pub)}" if pub else ""
        achados.append((anc[2] is not None or r.get("etapa_ref") is not None,
                        {"tipo": "documento", "doc": cam, "fonte": dict(r.get("fonte") or {}, documento=(r.get("fonte") or {}).get("documento") or edital),
                         "texto": f"prazo de recurso: {q:g} {un} a contar da publicação deste resultado{quando}"
                                  f", pelo item {(r.get('fonte') or {}).get('item') or '?'} do edital; confira a data final no documento"}))
    proprios = [x for k, x in achados if k]
    return proprios or [x for _, x in achados]


def montar_fila(concursos, avisos, hoje, base):
    linhas = [f"# Fila de alertas · {fmt(hoje)} · ENSAIO, não enviar", ""]
    if base:
        linhas += ["Execução de linha de base: sem estado anterior, por isso não há alerta de documento novo; só os agendados.", ""]
    total = 0
    por_conc = collections.defaultdict(dict)
    for (slug, area), itens in avisos.items():
        por_conc[slug][area] = itens
    for slug in sorted(por_conc):
        c = concursos[slug]
        nome, gerais = nome_concurso(c), por_conc[slug].get(None, [])
        alvos = [(a, gerais + its) for a, its in sorted(por_conc[slug].items(), key=lambda x: (x[0] is not None, x[0] or "")) if a is not None]
        if gerais:
            alvos.append((None, gerais))
        linhas.append(f"## {nome}")
        linhas.append("")
        for area, itens in alvos:
            if not itens:
                continue
            rot = f"área {area}, {c['_areas'].get(area, '')}".rstrip(", ") if area else (
                "todas as áreas" if len(alvos) == 1 else "demais áreas (só os avisos gerais)")
            if not area:
                # Conferência de 04/11/2026, UFBA 06: o aviso geral do período das provas ia também à área MED D99,
                # suspensa em 26/10; área suspensa ou cancelada não recebe aviso geral de datas
                fora = sorted(situacao(c)[1])
                if fora:
                    rot += f", exceto {'a área' if len(fora) == 1 else 'as áreas'} {', '.join(fora)} (suspensa ou cancelada)"
                    rot = rot.replace("todas as áreas, exceto", "todas as áreas exceto")
            # Aviso só de cota (decisão de 22/10): quem marcou cota recebe a mensagem completa no lugar da
            # outra, e quem não marcou recebe a mesma sem esses itens, se sobrar algum.
            geral, com_cota = podar_hoje(itens_do_publico(itens, False), hoje), podar_hoje(itens_do_publico(itens, True), hoje)
            if not com_cota:
                continue
            if len(geral) == len(com_cota):
                variantes = [("", False, com_cota)]
            else:
                variantes = ([("quem não marcou cota", False, geral)] if geral else []) + \
                            [("quem marcou cota, no lugar da outra" if geral else "só quem marcou cota", True, com_cota)]
            for quem, cota, its in variantes:
                total += 1
                linhas.append(f"**Para: {nome} · {rot}" + (f" · {quem}" if quem else "") + "**")
                linhas.append("")
                linhas.append("```")
                linhas.append(mensagem(c, area, its, hoje, cota=cota))
                linhas.append("```")
                linhas.append("")
    linhas.insert(2 if not base else 4, f"{total} mensagem(ns) em {len(por_conc)} concurso(s).\n")
    return "\n".join(linhas), total


def chave_gemea(x):
    """Mesmo dia, mesma hora e a mesma primeira oração do rótulo (até o ponto, o parêntese ou o ponto e vírgula), sem
    caixa nem acento. "Comparecimento ... da prova objetiva" e "... da prova dissertativa" não são gêmeas (USP RH 038)."""
    t = re.split(r"[.;(]", x["texto"].split(": ", 1)[-1])[0]
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return (x["data"], (x.get("hora") or "")[:5], " ".join(re.findall(r"\w+", t)))


COMECA_POR_DATA = re.compile(r"(?:até |de |a partir de )?\d{2}/\d{2}/\d{4}")


def sem_linha_gemea(ag):
    """Conferência de 13/12/2026, UFRPE 21: o fechamento do acesso de cada turno saía duas vezes, uma pelo Anexo I
    ("FECHAMENTO DO ACESSO AO LOCAL DO SORTEIO às 8 horas. Sorteio dos Turnos...") e outra pelo evento que o extrator
    criou para levar a eliminação ("Fechamento do acesso ao local do sorteio às 8 horas (...); será eliminado...").
    Das linhas gêmeas fica uma: a que fala da eliminação, ou a mais longa."""
    grupos = collections.defaultdict(list)
    for x in ag:
        if x.get("hora"):
            grupos[chave_gemea(x)].append(x)
    fora = set()
    for xs in grupos.values():
        if len(xs) > 1:
            fica = max(xs, key=lambda x: (bool(ELIMINA_NO_CORTE.search(x["texto"])), len(x["texto"])))
            fora.update(id(x) for x in xs if x is not fica)
    return [x for x in ag if id(x) not in fora]


def mensagem(c, area, itens, hoje, cota=False):
    """Mensagem de datas de um destinatário. cota=True é quem marcou cota no cadastro e recebe também os avisos
    "só cota"; os demais recebem a mesma mensagem sem eles (quem chama confere antes se sobrou algum item)."""
    itens = podar_hoje(itens_do_publico(itens, cota), hoje)
    nome = nome_concurso(c)
    cab = f"Radar Aula Nota 10 · {nome}" + (f" · {c['_areas'].get(area, 'área ' + area)}" if area else "")
    out = [cab, ""]
    vistos = set()
    sit = [x for x in itens if x["tipo"] == "situacao"]
    for x in sit:
        out.append(f"Atenção: {x['texto']}.")
    # mesmo arquivo publicado em dois links (UNESPAR 039, UNILA 259) é um documento só
    sha = docs_triados(c)
    docs = collections.OrderedDict()
    for x in itens:
        if x["tipo"] in ("documento", "data_nova", "mudanca"):
            docs.setdefault(x.get("grupo") or sha.get(x["doc"]) or x["doc"], []).append(x)
    for _, xs in docs.items():
        cam = xs[0]["doc"]
        cams = list(collections.OrderedDict((sha.get(x["doc"]) or x["doc"], x["doc"]) for x in xs).values())
        if len(cams) > 1 and all(x.get("grupo") for x in xs):
            # anexos republicados pela mesma retificação (UFMT 02, conferência de 28/12/2026): um bloco só
            out.append("Novos documentos publicados: " + "; ".join(c["_titulos"].get(k) or limpa_titulo(os.path.basename(k)) for k in cams))
            out.append("• " + xs[0]["texto_plural"][0].upper() + xs[0]["texto_plural"][1:])
            out.append("")
            continue
        # UNESPAR 023, conferência de 04/11/2026: com o mesmo arquivo em dois links, um título dizia a etapa e o outro não;
        # o aviso genérico sai quando o específico está no bloco, e o "saiu" vem antes do prazo que corre dele
        generico = "saiu " + DOC_AVISO["resultado_etapa"]
        if any(x["texto"].startswith("saiu o resultado ") and x["texto"] != generico for x in xs):
            xs = [x for x in xs if x["texto"] != generico]
        xs = sorted(xs, key=lambda x: 1 if x["texto"].startswith("prazo de recurso:") else 0)
        out.append(f"Novo documento publicado: {c['_titulos'].get(cam) or limpa_titulo(os.path.basename(cam))}")
        for x in xs:
            if x["texto"] in vistos:
                continue
            # UNILA 240, conferência de 01/11/2026: o mesmo arquivo em dois links dava "Saiu a lista ...: <rótulo>" por um
            # e "Saiu a lista ..." pelo outro, sem evento; a linha que só repete o começo de outra do bloco sai
            if any(y is not x and y["texto"].startswith(x["texto"] + ":") for y in xs):
                continue
            vistos.add(x["texto"])
            out.append("• " + x["texto"][0].upper() + x["texto"][1:])
        out.append("")
    # mesmo dia em ordem de hora: a chegada das 07:30 antes da prova das 09:00 (simulação de 12/10)
    # evento sem hora vai depois dos que têm hora no mesmo dia (UESC 050: "14/10 (08h): Sorteio; Prova Didática")
    ag = sorted((x for x in itens if x["tipo"] == "agendado"),
                key=lambda x: (x["data"], 0 if x.get("antes") else 1, (x.get("hora") or "99:99")[:5], x.get("ordem", 0)))
    # Conferência de 28/12/2026, UFG 22: a regra sem data própria ("com a antecedência especificada nas normas
    # complementares: Sorteio do ponto da prova escrita") abria a mensagem, antes da primeira data. A linha que não começa
    # por uma data nunca é a primeira: vai para logo depois do evento a que se refere, ou da primeira linha com data.
    if len(ag) > 1 and ag[0].get("antes") and not COMECA_POR_DATA.match(ag[0]["texto"]):
        k_ = next((n for n, x in enumerate(ag) if x.get("ev") == ag[0].get("ref_ev")), None)
        k_ = k_ if k_ is not None else next((n for n, x in enumerate(ag) if not x.get("antes")), None)
        if k_:
            ag = ag[1:k_ + 1] + [ag[0]] + ag[k_ + 1:]
    ag = sem_linha_gemea(ag)
    if ag:
        out.append("Datas que se aproximam:")
        for x in ag:
            if x["texto"] in vistos:
                continue
            vistos.add(x["texto"])
            out.append("• " + x["texto"])
        out.append("")
    if any(re.search(r"\b\d{2}:\d{2}\b", x["texto"]) for x in itens) and nota_fuso(c):
        out.append(nota_fuso(c))
        out.append("")
    fontes, docs_fonte = [], set()
    for x in itens:
        f = x.get("fonte") or {}
        if f.get("documento"):
            # UNESPAR 023, conferência de 04/11/2026: o mesmo PDF em dois links (mesmo sha256) virava duas fontes
            chave = (sha.get(f["documento"]) or f["documento"], str(f.get("item")))
            if chave in docs_fonte:
                continue
            docs_fonte.add(chave)
            s = c.get("_titulos", {}).get(f["documento"]) or limpa_titulo(os.path.basename(f["documento"]))
            nova = c.get("_superado_por", {}).get(f["documento"])
            if nova:  # IFMT 03, conferência de 01/11/2026: cronograma de 09/10 citado depois do "após recursos" de 14/10
                s += f" (há versão posterior: {c['_titulos'].get(nova) or limpa_titulo(os.path.basename(nova))})"
            s += f", item {f['item']}" if f.get("item") and str(f["item"]).lower() not in ("cronograma", "texto", "fecho") else ""
            if s not in fontes:
                fontes.append(s)
    if fontes:
        out.append("Fonte: " + "; ".join(fontes[:4]) + (" e outros" if len(fontes) > 4 else "") + ".")
    out.append(f"A informação oficial é sempre a do edital e dos documentos da instituição. Confira em {link(c)}.")
    out.append("")
    out.append("Para não receber mais, responda SAIR.")
    return "\n".join(out)


def mensagem_do_perfil(c, area, itens, hoje, perfil):
    """Mensagem de datas para um aluno do grupo, ou None se, pelo campo "cota" do cadastro dele, não sobra nada a avisar."""
    cota = publico_do_perfil(perfil)
    if not podar_hoje(itens_do_publico(itens, cota), hoje):
        return None
    return mensagem(c, area, itens, hoje, cota=cota)


def montar_relatorio(rel, agenda, total, hoje, base):
    if rel.get("concurso_novo"):
        rel["concurso_novo"] = [f"{len(rel['concurso_novo'])} extração(ões) nova(s), sem alerta de documento novo nesta execução: " + ", ".join(rel["concurso_novo"])]
    titulos = [("concurso_novo", "Concursos que entraram na base"),
               ("acervo", "Documentos antigos lidos hoje (não vão ao candidato)"),
               ("nao_triado", "Documentos vistos pelo vigia e ainda não lidos pelo extrator"),
               ("retido", "Alertas retidos: retificação vista pelo vigia e ainda não lida pelo extrator"),
               ("pendencia_vencida", "Pendências com prazo prometido vencido (documento talvez perdido pelo vigia)"),
               ("correcao_extrator", "Datas que mudaram sem documento novo (correção do extrator; não vão ao candidato)"),
               ("inconsistencia", "Possível erro no edital (decisão 2)"),
               ("escopo_sem_vaga", "Evento por área que não confere com as vagas (aviso geral foi a todas as áreas)"),
               ("sem_extracao", "Concursos vigiados sem extração (não geram alerta)"),
               ("vigia", "Vigia")]
    f = collections.Counter(x["forma"] for x in agenda)
    l = [f"# Relatório dos alertas · {fmt(hoje)}", "",
         f"{'Linha de base. ' if base else ''}Agenda com {len(agenda)} datas vigentes: {f['fixa']} fixas, {f['janela']} janelas, {f['relativa']} relativas e {f['condicionada']} condicionadas. Fila do dia com {total} mensagem(ns).", ""]
    for k, t in titulos:
        if rel.get(k):
            l.append(f"## {t} ({len(rel[k])})")
            l.append("")
            l += [f"- {x}" for x in rel[k][:60]]
            if len(rel[k]) > 60:
                l.append(f"- e mais {len(rel[k]) - 60}.")
            l.append("")
    return "\n".join(l)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vigia", required=True)
    ap.add_argument("--hoje", default=dt.date.today().isoformat())
    ap.add_argument("--anterior")
    ap.add_argument("--saida", required=True)
    a = ap.parse_args()
    hoje = D(a.hoje)
    anterior = json.load(open(a.anterior)) if a.anterior and os.path.exists(a.anterior) else None
    concursos, agenda, avisos, rel, estado, base = executar(a.vigia, hoje, anterior)
    os.makedirs(a.saida, exist_ok=True)
    fila, total = montar_fila(concursos, avisos, hoje, base)
    open(os.path.join(a.saida, f"fila-{hoje}.md"), "w").write(fila)
    open(os.path.join(a.saida, f"relatorio-{hoje}.md"), "w").write(montar_relatorio(rel, agenda, total, hoje, base))
    json.dump(agenda, open(os.path.join(a.saida, "agenda.json"), "w"), ensure_ascii=False)
    json.dump(estado, open(os.path.join(a.saida, "estado.json"), "w"), ensure_ascii=False)
    print(f"{hoje}: {len(agenda)} datas, {total} mensagens, base={base}, "
          + ", ".join(f"{k}={len(v)}" for k, v in rel.items()))


if __name__ == "__main__":
    main()
