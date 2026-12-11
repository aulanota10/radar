#!/usr/bin/env python3
"""Simulação da candidata de Letras (área 16) no IFMG 1077/2026, com a fila do envio (fila_envio.montar) dia a dia.
Uso: simula_ifmg.py RADAR_ALERTAS VIGIA_REDUZIDO INICIO FIM SAIDA.json"""
import sys, json, datetime as dt, importlib
radar, vigia, ini, fim, saida = sys.argv[1:6]
sys.path.insert(0, radar)
import fila_envio, agenda
SLUG, AREA = "ifmg-1077-2026", "16"
d, fimd = agenda.D(ini), agenda.D(fim)
anterior, out = None, []
while d <= fimd:
    fila, estado = fila_envio.montar(vigia, d, anterior)
    estado["gerado_em"] = d.isoformat()
    anterior = json.loads(json.dumps(estado))
    e = fila["editais"].get(SLUG)
    if e:
        dest = e["destinos"].get(AREA) or (e["destinos"].get("geral") if AREA not in e.get("fora", []) else None)
        if dest:
            out.append({"dia": d.isoformat(), "sem_cota": dest.get("sem_cota"), "com_cota": dest.get("com_cota"),
                        "por_cota": dest.get("por_cota", {})})
    d += dt.timedelta(days=1)
json.dump(out, open(saida, "w"), ensure_ascii=False, indent=1)
sem = sum(1 for x in out if x["sem_cota"]); com = sum(1 for x in out if x["com_cota"])
print(f"dias com mensagem: sem cota {sem}, com cota (sem modalidade) {com}")
