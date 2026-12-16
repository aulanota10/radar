#!/usr/bin/env python3
"""Exporta a agenda de datas para a área do aluno (alertas.aulanota10.com).

Gera um arquivo só, sem dado pessoal, com os concursos publicados no Radar (dados.js), as áreas de cada um e as
datas que ainda não passaram, já com o texto que os avisos usam: texto_data() e rotulo() do leitor agenda.py.
A página de datas da área segue assim a mesma regra dos avisos por construção: prazo sai como "até", janela longa
de evento pontual sai como "período provável", evento só de cota vem marcado para a área mostrar só a quem
marcou cota, e etapa interna da comissão não sai.

Desde 16/12/2026 cada vaga de edital com inscrição aberta ou por abrir leva também a leitura do requisito
(requisito_interpretado) e as datas de inscrição da própria vaga, para o botão "Buscar concursos para mim" da área.

A execução é sempre linha de base (sem estado anterior): não gera aviso e não toca em alertas/estado.

Uso:
  python3 alertas/exportar_area.py --vigia ../vigia-documentos --dados dados.js \
      --catalogo catalogo/formacoes.json --saida alertas/area/agenda-area.json [--hoje AAAA-MM-DD]

Quando só a hora da geração mudaria, o arquivo não é regravado, para o fluxo não fazer commit à toa.
"""
import argparse, datetime as dt, json, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agenda  # noqa: E402
import concurso_novo  # noqa: E402  (põe catalogo/ no caminho; daqui vêm as datas de inscrição de cada vaga)
from casamento import codigo_vaga, fim_inscricao  # noqa: E402

VERSAO = 1
FORA = {"suspensao", "retomada", "cancelamento", "publicacao_edital"}
SIGLA_DIDATICA = re.compile(r"\s*\(\s*PDD\s*\)|\bPDD\b")


def sem_sigla(t):
    """Nada do que o aluno lê usa a sigla da prova didática (decisão do Samuel): '(PDD)' sai e 'PDD' solto vira o nome."""
    if not t:
        return t
    t = SIGLA_DIDATICA.sub(lambda m: "" if "(" in m.group(0) else "prova de desempenho didático", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def ler_dados_js(caminho):
    """Lista de concursos do dados.js do Radar. Aceita também um .json já convertido (testes)."""
    if caminho.endswith(".json"):
        return json.load(open(caminho, encoding="utf-8"))
    js = ("global.window={};const fs=require('fs');"
          "eval(fs.readFileSync(process.argv[1],'utf8').replace(/^(const|let|var) (\\w+)\\s*=/mg,'window.$2 ='));"
          "process.stdout.write(JSON.stringify({atualizado:window.RADAR_ATUALIZADO||null,concursos:window.CONCURSOS}))")
    r = subprocess.run(["node", "-e", js, caminho], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def areas_do_evento(e, nomes_area, canceladas, sombra):
    """None = vale para todas as áreas; lista = só essas; lista vazia = ninguém (evento sai)."""
    fora = sombra.get(id(e), set())
    if e["escopo"] == "geral":
        if not fora or not fora <= set(nomes_area):
            return None
        return [a for a in nomes_area if a not in fora and a not in canceladas]
    return [a for a in e["escopo"] if a not in canceladas and a not in fora]


def avisos_previstos(e, eventos, tem_res_final):
    """Antecedência dos avisos agendados do evento, no formato [[marco, [dias]]], pela mesma função que o leitor usa
    (agenda.regra_agendada). A área do aluno mostra isso como "você é avisado N dias antes". None se não há aviso
    agendado; o aviso de documento novo não entra aqui, porque não tem data marcada."""
    regra, _ = agenda.regra_agendada(e, eventos, tem_res_final)
    return [[marco, sorted(ants, reverse=True)] for marco, ants in regra] if regra else None


def eventos_do_concurso(c, hoje):
    sit, canceladas = agenda.situacao(c)
    nomes_area = agenda.areas(c)
    sombra = agenda.sombras(c["eventos"])
    tem_res_final = agenda.tem_resultado_final(c["eventos"])
    out = []
    for n, e in enumerate(c["eventos"]):
        if e.get("estado") != "vigente" or e["tipo_evento"] in FORA or e.get("_resolvido") \
                or agenda.interno_da_comissao(e):
            continue
        f, i, j, h = agenda.intervalo(e["data"])
        if (j or i) and (j or i) < hoje:
            continue
        quais = areas_do_evento(e, nomes_area, canceladas, sombra)
        if quais is not None and not quais:
            continue
        periodo = agenda.periodo_da_prova(e) and not agenda.prova_com_dia_marcado(e, c["eventos"])
        rot = agenda.rotulo(e)
        if periodo:
            rot = agenda.sem_marca_de_periodo(rot)
        x = {"id": e.get("id") or f"n{n}", "tipo": e["tipo_evento"], "etapa": e.get("etapa_ref"),
             "areas": quais, "publico": "cota" if agenda.so_cota(e) else "todos",
             **({"cotas": agenda.modalidades_cota(e.get("descricao_literal"))} if agenda.so_cota(e) else {}),
             "ini": i.isoformat() if i else None, "fim": j.isoformat() if j else None, "hora": h,
             "quando": sem_sigla(agenda.texto_data(e["data"], hoje, e["tipo_evento"], e.get("etapa_ref"))),
             "rotulo": sem_sigla(rot)}
        if periodo:
            x["nota"] = agenda.AVISO_PERIODO
        if e.get("_conta"):
            x["nota"] = sem_sigla("Data calculada pela regra do edital: " + str(e["_conta"]))
        previstos = avisos_previstos(e, c["eventos"], tem_res_final)
        if previstos:
            x["avisos"] = previstos
        out.append(x)
    return sit, sorted(canceladas), out


def sem_repetidas(evs):
    """O mesmo texto na mesma data para o mesmo público é uma linha só (IFMG 1077: "Realização das Provas Objetiva
    e Dissertativa" vem de dois eventos, um por prova), como a mensagem de datas já faz."""
    vistos, out = set(), []
    for x in evs:
        k = (json.dumps(x["areas"]), x["publico"], x["quando"], x["rotulo"])
        if k not in vistos:
            vistos.add(k)
            out.append(x)
    return out


REQUISITO_MAX = 700


def requisitos(c):
    """Requisito literal de formação de cada vaga, pelo código da área. Pedido do Samuel em 10/12/2026 (seção 16):
    ao escolher a área, o aluno vê o requisito e é lembrado de conferir no edital se tem a habilitação exigida.
    É texto do edital, público; a área não julga se a formação do aluno atende."""
    out = {}
    for v in c.get("vagas") or []:
        lit = v.get("requisito_literal")
        if not lit:
            continue
        cod = v.get("codigo") or {}
        cod = str(cod.get("numero") or cod.get("literal") or "") if isinstance(cod, dict) else str(cod)
        t = sem_sigla(" ".join(str(agenda.val(lit)).split()))
        if len(t) > REQUISITO_MAX:
            t = t[:REQUISITO_MAX - 1].rsplit(" ", 1)[0] + "…"
        out.setdefault(cod, t)
    return out


NA_BUSCA_SEM_DATA = {"aberta", "abre_em_breve"}


def _sem_sigla_na_leitura(x):
    """Só as notas e as outras exigências da leitura do requisito são texto para o aluno; nomes de área ficam."""
    if isinstance(x, dict):
        return {k: (sem_sigla(w) if k == "nota" and isinstance(w, str)
                    else [sem_sigla(i) if isinstance(i, str) else i for i in w] if k == "outras_exigencias" and isinstance(w, list)
                    else _sem_sigla_na_leitura(w)) for k, w in x.items()}
    if isinstance(x, list):
        return [_sem_sigla_na_leitura(i) for i in x]
    return x


def vagas_da_busca(c, situacao_radar, canceladas, hoje):
    """{código: campos} das vagas que entram em "Buscar concursos para mim" (decisão do Samuel de 16/12/2026: só
    edital com inscrição aberta ou por abrir). Vale a data da própria vaga na extração, porque a situação do Radar
    é a do conjunto (UERJ 2026 aberta com cada edital já encerrado); sem data na extração, vale a do Radar. Leva a
    leitura do requisito, que a área casa com o Perfil, e as datas de inscrição da vaga."""
    if agenda.situacao(c)[0] != "ativo":
        return {}
    out = {}
    for v in c.get("vagas") or []:
        cod = codigo_vaga(v)
        if cod in out or cod in canceladas or not v.get("requisito_interpretado") \
                or (v.get("vagas_imediatas") == 0 and not v.get("limite_aprovados")):
            continue
        fim = fim_inscricao(c, cod)
        fim = str(fim)[:10] if fim else None
        if not (fim >= hoje.isoformat() if fim else situacao_radar in NA_BUSCA_SEM_DATA):
            continue
        ini, hora = concurso_novo.inscricao(c, cod, fim)
        out[cod] = {"inscricao_fim": fim, "inscricao_inicio": ini.isoformat() if ini else None, "hora_fim": hora,
                    "requisito_interpretado": _sem_sigla_na_leitura(v["requisito_interpretado"])}
    return out


def areas_do_concurso(c, canceladas, situacao_radar=None, hoje=None):
    lot = agenda.lotacoes(c)
    req = requisitos(c)
    busca = vagas_da_busca(c, situacao_radar, canceladas, hoje) if hoje else {}
    return [{"id": cod, "nome": str(agenda.val(nome) or f"área {cod}"),
             **({"unidade": lot[cod]} if lot.get(cod) else {}),
             **({"requisito": req[cod]} if req.get(cod) else {}),
             **({"fora": True} if cod in canceladas else {}),
             **busca.get(cod, {})}
            for cod, nome in agenda.areas(c).items()]


def do_concurso(c, d, hoje):
    """Campos de um concurso com extração: nome com o número do edital, link, situação, áreas e datas."""
    sit, canceladas, evs = eventos_do_concurso(c, hoje)
    u = agenda.link(c)
    req = requisitos(c)
    item = {"nome": agenda.nome_concurso(c), "link": u if u.startswith("http") else d.get("link_oficial"),
            **({"requisito": next(iter(req.values()))} if len(set(req.values())) == 1 and req else {}),
            "situacao": sit, "eventos": sem_repetidas(evs),
            "areas": areas_do_concurso(c, canceladas, (d.get("inscricao") or {}).get("situacao"), hoje)}
    fuso = agenda.nota_fuso(c, onde="desta página")
    if fuso:
        item["fuso"] = fuso
    return item


def montar(vigia, dados, catalogo, hoje):
    concursos, *_ = agenda.executar(vigia, hoje, None)
    pac_f = os.path.join(vigia, "extracoes", "pacotes.json")
    pacotes = json.load(open(pac_f, encoding="utf-8")) if os.path.exists(pac_f) else {}
    lista = []
    for d in dados["concursos"]:
        slug = d["id"]
        c = concursos.get(slug)
        base = {"sigla": d.get("sigla"), "instituicao": d.get("instituicao"), "uf": d.get("uf"),
                "nivel": d.get("nivel"), "inscricao": (d.get("inscricao") or {}).get("situacao")}
        membros = [concursos[m] for m in pacotes.get(slug, []) if m in concursos] if c is None else []
        if membros:
            # Decisão do Samuel de 10/12/2026: o Radar pode mostrar vários editais juntos (UERJ 2026, UNIFESP
            # 2026), mas a escolha e os alertas são por edital. Cada edital do conjunto entra como um concurso,
            # com o próprio número no nome, e "grupo" guarda o id do conjunto no Radar.
            for m in membros:
                ed = agenda.val(m.get("numero_edital"))
                lista.append(dict(base, id=m["_slug"], edital=f"Edital {ed}" if ed else None, grupo=slug,
                                  **do_concurso(m, d, hoje)))
        elif c is None:
            # no Radar e ainda sem extração: o aluno pode acompanhar, e as datas chegam quando a extração existir
            m = re.match(r".*?-(\d+)-(\d{4})$", slug)
            lista.append(dict(base, id=slug, edital=d.get("numero_edital"),
                              nome=f"{d.get('sigla') or slug}" + (f" {m.group(1)}/{m.group(2)}" if m else ""),
                              link=d.get("link_oficial"), situacao="ativo", sem_extracao=True, areas=[], eventos=[]))
        else:
            lista.append(dict(base, id=slug, edital=d.get("numero_edital"), **do_concurso(c, d, hoje)))
    cat = json.load(open(catalogo, encoding="utf-8")) if catalogo else {}
    return {"versao": VERSAO, "hoje": hoje.isoformat(), "radar_atualizado": dados.get("atualizado"),
            "concursos": lista,
            "formacoes": sorted({f["nome"] for f in cat.get("formacoes", []) if f.get("nome")}),
            "areas_capes": [a["nome"] for a in cat.get("areas_avaliacao", [])]}


def gravar(novo, saida, agora=None):
    """Grava só quando o conteúdo mudou (fora a hora da geração). Devolve True se gravou."""
    if os.path.exists(saida):
        try:
            velho = json.load(open(saida, encoding="utf-8"))
            velho.pop("gerado_em", None)
            if velho == novo:
                return False
        except ValueError:
            pass
    agora = agora or dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    os.makedirs(os.path.dirname(os.path.abspath(saida)), exist_ok=True)
    tmp = saida + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict(novo, gerado_em=agora.strftime("%Y-%m-%dT%H:%M:%SZ")), f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, saida)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vigia", required=True)
    ap.add_argument("--dados", required=True)
    ap.add_argument("--catalogo")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--hoje")
    a = ap.parse_args()
    fortaleza = dt.timezone(dt.timedelta(hours=-3))
    hoje = agenda.D(a.hoje) if a.hoje else dt.datetime.now(fortaleza).date()
    novo = montar(a.vigia, ler_dados_js(a.dados), a.catalogo, hoje)
    com_datas = sum(1 for c in novo["concursos"] if c["eventos"])
    if len(novo["concursos"]) < 10 or com_datas < len(novo["concursos"]) // 2:
        # dados.js ou extrações vieram truncados: melhor a área ficar com o arquivo anterior
        sys.exit(f"PARADO: {len(novo['concursos'])} concursos, {com_datas} com datas; arquivo não gravado.")
    mudou = gravar(novo, a.saida)
    print(f"{hoje}: {len(novo['concursos'])} concursos, {com_datas} com datas, "
          f"{sum(len(c['eventos']) for c in novo['concursos'])} datas; {'gravado' if mudou else 'sem mudança'}")


if __name__ == "__main__":
    main()
