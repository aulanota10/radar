"""Mede o efeito de uma mudança no casamento: grava a decisão de cada perfil em cada vaga ativa e compara duas medidas.

Perfis: os 92 de alertas/perfis-ensaio.json, os 6 de testes/perfis_exemplo.json e os 25 escritos como um aluno
digita, em testes/perfis_grafia_aluno.json (123 ao todo).

  python3 catalogo/medir_casamento.py medir --vigia ../vigia-documentos --saida /tmp/antes.json
  (aplique a mudança)
  python3 catalogo/medir_casamento.py medir --vigia ../vigia-documentos --saida /tmp/depois.json
  python3 catalogo/medir_casamento.py comparar /tmp/antes.json /tmp/depois.json [--listar pode_servir]
"""
import argparse, collections, datetime as dt, json, os, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import casamento as C  # noqa: E402

PERFIS = ("../alertas/perfis-ensaio.json", "testes/perfis_exemplo.json", "testes/perfis_grafia_aluno.json")


def perfis():
    return [p for f in PERFIS for p in json.load(open(os.path.join(AQUI, f), encoding="utf-8"))]


def medir(vigia, hoje):
    cat, concursos, out = C.Catalogo.carregar(), C.agenda.ler_concursos(vigia), {}
    for p in perfis():
        for r in C.casar(cat, concursos, p, hoje):
            if not r["excluida"]:
                out[f"{r['concurso']}|{r['vaga']}|{p['id']}"] = [r["nivel"], "; ".join(r["motivos"]), r["inscricao_aberta"] is True]
    return out


def comparar(a, b, listar):
    print("antes ", dict(collections.Counter(x[0] for x in a.values())))
    print("depois", dict(collections.Counter(x[0] for x in b.values())))
    comuns = a.keys() & b.keys()
    if len(comuns) != len(a) or len(comuns) != len(b):
        print(f"atenção: só {len(comuns)} decisões existem nas duas medidas ({len(a)} e {len(b)})")
    mud = [k for k in sorted(comuns) if a[k][0] != b[k][0]]
    for (x, y), n in collections.Counter((a[k][0], b[k][0]) for k in mud).most_common():
        print(f"{x} -> {y}: {n}, {sum(b[k][2] for k in mud if (a[k][0], b[k][0]) == (x, y))} em vaga com inscrição aberta")
    print("só o motivo mudou:", sum(a[k][0] == b[k][0] and a[k][1] != b[k][1] for k in comuns))
    for k in mud:
        if b[k][0] == listar or a[k][0] == listar:
            print(f"  {k}: {a[k][0]} -> {b[k][0]}: {b[k][1]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="acao", required=True)
    m = sub.add_parser("medir")
    m.add_argument("--vigia", required=True)
    m.add_argument("--saida", required=True)
    m.add_argument("--hoje", default=dt.date.today().isoformat())
    c = sub.add_parser("comparar")
    c.add_argument("antes")
    c.add_argument("depois")
    c.add_argument("--listar", help="lista as decisões que entraram ou saíram deste nível")
    a = ap.parse_args()
    if a.acao == "medir":
        json.dump(medir(a.vigia, dt.date.fromisoformat(a.hoje)), open(a.saida, "w", encoding="utf-8"), ensure_ascii=False)
    else:
        comparar(json.load(open(a.antes, encoding="utf-8")), json.load(open(a.depois, encoding="utf-8")), a.listar)


if __name__ == "__main__":
    main()
