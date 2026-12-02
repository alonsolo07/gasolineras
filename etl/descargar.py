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

# Se prueban en orden: el endpoint nuevo y, si falla, el antiguo.
URLS = [
    "https://energia.serviciosmin.gob.es/ServiciosRestCarburantes/PreciosCarburantes/EstacionesTerrestres/",
    "https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/PreciosCarburantes/EstacionesTerrestres/",
]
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


CABECERAS = {
    "Accept": "application/json, application/xml;q=0.9, */*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9",
    "Referer": "https://geoportalgasolineras.es/",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
}


def _nombre_xml(tag):
    """'Precio_x0020_Gasoleo_x0020_A' -> 'Precio Gasoleo A' (igual que en el JSON)."""
    import re
    tag = tag.rsplit("}", 1)[-1]
    return re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m.group(1), 16)), tag)


def interpretar(cuerpo):
    """Acepta JSON o XML y devuelve {'Fecha': ..., 'ListaEESSPrecio': [...]}."""
    texto = cuerpo.decode("utf-8-sig")
    if texto.lstrip().startswith(("{", "[")):
        return json.loads(texto)
    import xml.etree.ElementTree as ET
    raiz = ET.fromstring(texto)
    fecha, lista = None, []
    for el in raiz.iter():
        nombre = _nombre_xml(el.tag)
        if nombre == "Fecha" and fecha is None:
            fecha = (el.text or "").strip()
        elif nombre == "ListaEESSPrecio":
            for est in el:
                lista.append({_nombre_xml(c.tag): (c.text or "").strip() for c in est})
    if not fecha or not lista:
        raise ValueError("respuesta XML sin Fecha o sin estaciones")
    return {"Fecha": fecha, "ListaEESSPrecio": lista}


def _con_urllib(legacy, url):
    import ssl
    ctx = ssl.create_default_context()
    if legacy:                                   # servidores antiguos que OpenSSL 3 rechaza
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
    req = urllib.request.Request(url, headers=CABECERAS)
    with urllib.request.urlopen(req, timeout=90, context=ctx) as r:
        return interpretar(r.read())


def _con_curl(url):                              # otra pila TLS distinta a la de Python
    import subprocess
    cmd = ["curl", "-sS", "--fail", "--max-time", "120", "--tlsv1.2", url]
    for k, v in CABECERAS.items():
        cmd += ["-H", f"{k}: {v}"]
    return interpretar(subprocess.run(cmd, capture_output=True, check=True).stdout)


def descargar(reintentos=3):
    for i in range(reintentos):
        for url in URLS:
            host = url.split("/")[2]
            for nombre, f in (("urllib", lambda u=url: _con_urllib(False, u)),
                              ("urllib TLS compatible", lambda u=url: _con_urllib(True, u)),
                              ("curl", lambda u=url: _con_curl(u))):
                try:
                    datos = f()
                    print(f"Descarga correcta: {host} ({nombre})", file=sys.stderr)
                    return datos
                except Exception as ex:
                    print(f"[{host} · {nombre}] fallo: {ex}", file=sys.stderr)
        if i < reintentos - 1:
            espera = 20 * (i + 1)
            print(f"Ronda {i + 1} fallida; reintento en {espera} s", file=sys.stderr)
            time.sleep(espera)
    raise SystemExit("El Ministerio no responde desde este equipo")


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
