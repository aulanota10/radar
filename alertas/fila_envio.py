#!/usr/bin/env python3
"""Fila do envio diário dos alertas para a área do aluno (alertas.aulanota10.com).

Decisão do Samuel de 10/12/2026 (seção 16/23): a fila do dia nasce aqui, no fluxo fila-envio.yml do GitHub
Actions, e o servidor da área só baixa, casa com os alunos e envia às 14h. A fila não tem dado pessoal: as
mensagens são por edital, área e público (quem não marcou cota e cada modalidade de cota), no mesmo texto do leitor
agenda.py, sem a linha de fonte (decisão de 12/10/2026) e sem o "responda SAIR", porque o e-mail leva o link
de ajuste dos avisos no rodapé. A fila vai cifrada com a chave pública do servidor (cifra.py): o repositório
é público, e só o servidor lê as mensagens prontas.

O estado de ontem fica em alertas/envio/estado.json, separado do estado do ensaio (alertas/estado/), que a
tarefa de agente do ensaio regrava às 13h12; com um arquivo só, uma rodada apagaria o "documento novo" da outra.
Sem estado anterior a execução é linha de base: só os avisos agendados, sem documento novo e sem concurso novo.
Uma rodada por dia: se o estado já é de hoje, nada muda (a não ser com --forcar), para uma segunda rodada não
engolir o documento novo que a primeira já mandou para a fila.

Junto vão os editais novos do dia (concurso novo), com as vagas, o requisito interpretado e o prazo de
inscrição; o casamento com a formação do aluno roda no servidor, numa cópia revisada do catalogo/casamento.py.

Uso:
  python3 alertas/fila_envio.py --vigia ../vigia --estado alertas/envio/estado.json \
      --chave alertas/envio/chave-servidor.txt --saida alertas/envio [--hoje AAAA-MM-DD] [--forcar] [--aberta]
  (--aberta grava também a fila sem cifra, só para teste local; nunca usar no fluxo)
"""
import argparse, collections, datetime as dt, itertools, json, os, re, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(AQUI, "..", "catalogo"))

import agenda  # noqa: E402
import cifra  # noqa: E402
import concurso_novo  # noqa: E402
import modelos  # noqa: E402
from exportar_area import SIGLA_DIDATICA  # noqa: E402
import casamento  # noqa: E402

VERSAO = 1
FORTALEZA = dt.timezone(dt.timedelta(hours=-3))
# O envio sai às 14h: o que era de hoje e começou antes disso já passou quando o aluno lê.
CORTE = "14:00"


def sem_sigla_linha(t):
    t = SIGLA_DIDATICA.sub(lambda m: "" if "(" in m.group(0) else "prova de desempenho didático", t)
    return re.sub(r"[ \t]{2,}", " ", t).rstrip()


def texto_do_aluno(msg):
    """Corpo da mensagem do leitor sem o cabeçalho (a área monta o seu, com o nome do edital), sem a linha de
    fonte e sem o "responda SAIR"; blocos separados por linha em branco, itens começando por "• "."""
    linhas = msg.split("\n")[1:]
    fora = ("Fonte: ", "Para não receber mais")
    linhas = [sem_sigla_linha(l) for l in linhas if not l.startswith(fora)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()


MODALIDADES = sorted(agenda.MODALIDADES_COTA)
COMBINACOES = [list(c) for n in range(1, len(MODALIDADES) + 1) for c in itertools.combinations(MODALIDADES, n)]


def variantes(c, area, itens, hoje):
    """{"com_cota": texto, "sem_cota": texto ou None, "por_cota": {"modalidade,modalidade": texto ou None}}, ou None se
    não há nada a avisar. com_cota é para quem marcou cota sem dizer a modalidade; por_cota só traz as combinações de
    modalidades cuja mensagem difere da sem cota (pedido do Samuel em 10/12/2026: heteroidentificação e avaliação da
    deficiência têm datas diferentes); a combinação que não aparece recebe a sem cota."""
    com = agenda.podar_hoje(agenda.itens_do_publico(itens, True), hoje)
    if not com:
        return None
    sem = agenda.podar_hoje(agenda.itens_do_publico(itens, False), hoje)
    out = {"com_cota": texto_do_aluno(agenda.mensagem(c, area, itens, hoje, cota=True)),
           "sem_cota": texto_do_aluno(agenda.mensagem(c, area, itens, hoje, cota=False)) if sem else None,
           "por_cota": {}}
    if len(com) != len(sem):
        for mods in COMBINACOES:
            meus = agenda.podar_hoje(agenda.itens_do_publico(itens, mods), hoje)
            if len(meus) != len(sem):
                out["por_cota"][",".join(mods)] = texto_do_aluno(agenda.mensagem(c, area, itens, hoje, cota=mods))
    return out


def editais_do_dia(concursos, avisos, hoje):
    """Mensagens por edital. destinos["geral"] vale para quem acompanha o edital inteiro ou uma área sem aviso
    próprio (menos as áreas em "fora", suspensas ou canceladas); destinos[área] já inclui os avisos gerais."""
    por_conc = collections.defaultdict(dict)
    for (slug, area), itens in avisos.items():
        por_conc[slug][area] = itens
    out = {}
    for slug in sorted(por_conc):
        c = concursos[slug]
        gerais = por_conc[slug].get(None, [])
        destinos = {}
        for area, its in por_conc[slug].items():
            v = variantes(c, area, its if area is None else gerais + its, hoje)
            if v:
                destinos["geral" if area is None else area] = v
        if destinos:
            out[slug] = {"nome": agenda.nome_concurso(c), "link": agenda.link(c),
                         "areas": {k: str(agenda.val(v) or f"área {k}") for k, v in (c.get("_areas") or {}).items()},
                         "fora": sorted(agenda.situacao(c)[1]), "destinos": destinos}
    return out


def vagas_do_concurso(c, hoje):
    sit, canceladas = agenda.situacao(c)
    out = []
    for v in c.get("vagas") or []:
        cod = casamento.codigo_vaga(v)
        excl = None
        if sit != "ativo":
            excl = f"concurso {sit}"
        elif cod in canceladas:
            excl = "área cancelada"
        elif v.get("vagas_imediatas") == 0 and not v.get("limite_aprovados"):
            excl = "vaga suprimida (zero vagas)"
        fim = casamento.fim_inscricao(c, cod)
        fim = str(fim)[:10] if fim else None
        ini, hora = concurso_novo.inscricao(c, cod, fim)
        out.append({"codigo": cod, "area": v.get("area_conhecimento"), "excluida": excl,
                    "requisito_interpretado": v.get("requisito_interpretado"),
                    "requisito_literal": modelos.limpa(v["requisito_literal"]) if v.get("requisito_literal") else None,
                    "area_conhecimento": v.get("area_conhecimento"),
                    "inscricao_inicio": ini.isoformat() if ini else None, "inscricao_fim": fim, "hora_fim": hora})
    return out


def concursos_novos(concursos, anterior, hoje, vigia):
    """Editais cuja primeira extração apareceu desde a rodada anterior e que foram publicados há no máximo
    JANELA_RECENTE dias (mesma regra do ensaio, concurso_novo.py)."""
    if not anterior:
        return []
    registro = agenda.ler_registro(vigia)
    conhecidos = set(anterior.get("concursos", {}))
    out = []
    for slug in sorted(s for s in concursos if s not in conhecidos):
        c = concursos[slug]
        ok, _, _ = concurso_novo.recente_para_novo(c, hoje, registro)
        if not ok:
            continue
        out.append({"id": slug, "nome": agenda.nome_concurso(c), "link": agenda.link(c),
                    "vagas": vagas_do_concurso(c, hoje)})
    return out


def montar(vigia, hoje, anterior):
    agenda.CORTE_HOJE, agenda.HORA_RODADA = CORTE, CORTE
    # Desde 10/12/2026 a fila roda também no sábado (decisão do Samuel: o envio aos alunos sai todos os dias). A regra
    # do leitor não mudou: o compromisso de sábado continua avisado na sexta, como véspera (agenda.SEM_RODADA), porque
    # o aviso do próprio dia sairia às 14h, depois de quase tudo o que acontece de manhã. O que a rodada de sábado
    # traz é o gatilho que cai no sábado (dois dias antes de um resultado de segunda, prazo que termina no domingo),
    # que antes só saía no domingo.
    concursos, agenda_, avisos, rel, estado, base = agenda.executar(vigia, hoje, anterior)
    fila = {"versao": VERSAO, "dia": hoje.isoformat(), "base": base,
            "editais": editais_do_dia(concursos, avisos, hoje),
            "concursos_novos": concursos_novos(concursos, anterior, hoje, vigia)}
    return fila, estado


def resumo(fila):
    n = sum(1 for e in fila["editais"].values() for d in e["destinos"].values() for k in ("com_cota", "sem_cota") if d.get(k))
    return {"dia": fila["dia"], "base": fila["base"], "editais": len(fila["editais"]), "mensagens": n,
            "concursos_novos": len(fila["concursos_novos"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vigia", required=True)
    ap.add_argument("--estado", required=True, help="estado de ontem; é regravado com o de hoje")
    ap.add_argument("--chave", required=True, help="chave pública do servidor (cifra.py)")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--hoje")
    ap.add_argument("--forcar", action="store_true")
    ap.add_argument("--aberta", action="store_true")
    a = ap.parse_args()
    hoje = agenda.D(a.hoje) if a.hoje else dt.datetime.now(FORTALEZA).date()
    anterior = json.load(open(a.estado, encoding="utf-8")) if os.path.exists(a.estado) else None
    if anterior and anterior.get("gerado_em") == hoje.isoformat() and not a.forcar:
        print(f"{hoje}: a fila de hoje já foi gerada; nada mudou.")
        return
    chave = open(a.chave, encoding="utf-8").read().strip()
    fila, estado = montar(a.vigia, hoje, anterior)
    fila["gerado_em"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    os.makedirs(a.saida, exist_ok=True)
    corpo = json.dumps(fila, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(os.path.join(a.saida, "fila.cifrada.json"), "w", encoding="utf-8") as f:
        json.dump(cifra.cifrar(corpo, chave), f)
    if a.aberta:
        open(os.path.join(a.saida, "fila.aberta.json"), "wb").write(corpo)
    r = dict(resumo(fila), gerado_em=fila["gerado_em"])
    with open(os.path.join(a.saida, "ultima.json"), "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
    tmp = a.estado + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False)
    os.replace(tmp, a.estado)
    print(f"{hoje}: {r['mensagens']} mensagem(ns) em {r['editais']} edital(is), {r['concursos_novos']} concurso(s) novo(s), base={r['base']}")


if __name__ == "__main__":
    main()
