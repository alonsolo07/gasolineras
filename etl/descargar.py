#!/usr/bin/env python3
"""Descarga los precios del Ministerio y genera web/data/gasolineras.json.

  python etl/descargar.py              -> JSON + histórico en db/historico.sqlite
  python etl/descargar.py --solo-json  -> solo el JSON (lo usa GitHub Actions)

Solo usa la biblioteca estándar de Python (no hace falta pip install).
"""
import argparse
import json
import sqlite3
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

URL = ("https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/"
       "PreciosCarburantes/EstacionesTerrestres/")
RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "web" / "data" / "gasolineras.json"
BD = RAIZ / "db" / "historico.sqlite"
MIN_ESTACIONES = 5000        # si baja de aquí, algo falla: mejor no publicar

PRODUCTOS = {
    "g95": "Precio Gasolina 95 E5",
    "g98": "Precio Gasolina 98 E5",
    "ga": "Precio Gasoleo A",
    "gb": "Precio Gasoleo B",
}


def num(txt):
    txt = (txt or "").strip().replace(",", ".")
    return float(txt) if txt else None


def descargar(reintentos=6):
    req = urllib.request.Request(URL, headers={
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "es-ES,es;q=0.9",
        "Referer": "https://geoportalgasolineras.es/",
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    })
    for i in range(reintentos):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except Exception as ex:
            if i == reintentos - 1:
                raise
            espera = 20 * (i + 1)
            print(f"Intento {i + 1} fallido ({ex}); reintento en {espera} s", file=sys.stderr)
            time.sleep(espera)


def transformar(datos):
    fecha = datetime.strptime(datos["Fecha"], "%d/%m/%Y %H:%M:%S")
    estaciones = []
    for e in datos["ListaEESSPrecio"]:
        if e.get("Tipo Venta") == "R":          # venta restringida a socios
            continue
        lat, lon = num(e["Latitud"]), num(e["Longitud (WGS84)"])
        if lat is None or lon is None:
            continue
        fila = {
            "id": e["IDEESS"], "lat": lat, "lon": lon,
            "rotulo": e["Rótulo"].strip(), "dir": e["Dirección"].strip(),
            "mun": e["Municipio"], "prov": e["Provincia"],
            "horario": e["Horario"],
        }
        for k, campo in PRODUCTOS.items():
            fila[k] = num(e.get(campo))
        estaciones.append(fila)
    return fecha, estaciones


def guardar_json(fecha, estaciones):
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(
        {"fecha": fecha.isoformat(), "estaciones": estaciones},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def guardar_historico(fecha, estaciones):
    BD.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(BD)
    con.execute("""CREATE TABLE IF NOT EXISTS estaciones(
        id TEXT PRIMARY KEY, rotulo TEXT, dir TEXT, mun TEXT, prov TEXT,
        lat REAL, lon REAL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS precios(
        fecha TEXT, id TEXT, g95 REAL, g98 REAL, ga REAL, gb REAL,
        PRIMARY KEY (fecha, id))""")
    con.executemany("INSERT OR REPLACE INTO estaciones VALUES (?,?,?,?,?,?,?)",
        [(f["id"], f["rotulo"], f["dir"], f["mun"], f["prov"], f["lat"], f["lon"])
         for f in estaciones])
    con.executemany("INSERT OR IGNORE INTO precios VALUES (?,?,?,?,?,?)",
        [(fecha.isoformat(), f["id"], f["g95"], f["g98"], f["ga"], f["gb"])
         for f in estaciones])
    con.commit()
    con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo-json", action="store_true", help="no escribir el histórico SQLite")
    args = ap.parse_args()
    fecha, estaciones = transformar(descargar())
    if len(estaciones) < MIN_ESTACIONES:
        sys.exit(f"Solo {len(estaciones)} estaciones: respuesta sospechosa, no se publica.")
    guardar_json(fecha, estaciones)
    if not args.solo_json:
        guardar_historico(fecha, estaciones)
    print(f"{len(estaciones)} estaciones · {fecha}")


if __name__ == "__main__":
    main()
