#!/usr/bin/env python3
"""Descarga los puntos de recarga eléctrica (DGT / MITERD, DATEX II v3) y genera
web/data/cargadores.json.

  python etl/cargadores.py

El listado oficial NO trae precios ni si el cargador está libre: la app deja que
cada persona apunte su precio por operador.
Solo usa la biblioteca estándar de Python.
"""
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

URL = "https://infocar.dgt.es/datex2/v3/miterd/EnergyInfrastructureTablePublication/electrolineras.xml"
RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "web" / "data" / "cargadores.json"
MIN_SITIOS = 1000            # si salen menos, algo ha cambiado en el formato: no se publica
CABECERAS = {
    "Accept": "application/xml, */*;q=0.8",
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
}


def bajar(destino):
    for i in range(3):
        try:
            req = urllib.request.Request(URL, headers=CABECERAS)
            with urllib.request.urlopen(req, timeout=180) as r, open(destino, "wb") as f:
                while True:
                    trozo = r.read(1 << 20)
                    if not trozo:
                        return
                    f.write(trozo)
        except Exception as ex:
            print(f"[urllib] fallo: {ex}", file=sys.stderr)
        try:
            cmd = ["curl", "-sS", "--fail", "--max-time", "300", "-o", str(destino), URL]
            for k, v in CABECERAS.items():
                cmd += ["-H", f"{k}: {v}"]
            subprocess.run(cmd, check=True, capture_output=True)
            return
        except Exception as ex:
            print(f"[curl] fallo: {ex}", file=sys.stderr)
        time.sleep(20 * (i + 1))
    raise SystemExit("La DGT no responde")


def ln(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def texto_de(el, nombre):
    """Texto del primer descendiente 'nombre' (si es multilingüe, su primer <value>)."""
    for d in el.iter():
        if ln(d.tag) == nombre:
            for v in d.iter():
                if ln(v.tag) == "value" and (v.text or "").strip():
                    return v.text.strip()
            if (d.text or "").strip():
                return d.text.strip()
    return ""


def num(t):
    try:
        return float(str(t).replace(",", "."))
    except (TypeError, ValueError):
        return None


def tipo_conector(t):
    t = t.lower()
    if "combo" in t or "ccs" in t:
        return "CCS"
    if "chademo" in t:
        return "CHAdeMO"
    if "tesla" in t:
        return "Tesla"
    if "t2" in t or "type2" in t or "tipo2" in t:
        return "T2"
    if "schuko" in t or "domestic" in t or "cee7" in t:
        return "Schuko"
    return "Otro"


def sitio(el, n):
    lat = lon = None
    for d in el.iter():
        nombre = ln(d.tag)
        if nombre == "latitude" and lat is None:
            lat = num(d.text)
        elif nombre == "longitude" and lon is None:
            lon = num(d.text)
    if lat is None or lon is None or not (27 < lat < 44.5 and -19 < lon < 5):
        return None
    op = ""
    for d in el.iter():
        if ln(d.tag) == "operator":
            op = texto_de(d, "name") or (d.text or "").strip() or d.get("id", "")
            break
    potencias, conectores, puntos, h24 = [], Counter(), 0, False
    for d in el.iter():
        nombre = ln(d.tag)
        if nombre in ("maxPowerAtSocket", "availableChargingPower", "outputPower", "maximumPower"):
            v = num(d.text)
            if v:
                potencias.append(v / 1000 if v >= 1000 else v)       # W -> kW
        elif nombre == "connectorType" and (d.text or "").strip():
            conectores[tipo_conector(d.text)] += 1
        elif nombre in ("refillPoint", "electricChargingPoint"):
            puntos += 1
        elif re.search(r"24|allhours|twentyfour|allday", nombre, re.I) and (d.text or "").strip().lower() == "true":
            h24 = True
        elif nombre == "value" and re.search(r"\b24\s*h|24/7|24 horas", d.text or "", re.I):
            h24 = True
    return {
        "id": "e" + (el.get("id") or str(n)),
        "lat": round(lat, 5), "lon": round(lon, 5),
        "nombre": texto_de(el, "name"), "op": op,
        "mun": texto_de(el, "city") or texto_de(el, "municipality") or texto_de(el, "town"),
        "dir": texto_de(el, "addressLine") or texto_de(el, "address"),
        "kw": round(max(potencias), 1) if potencias else 0,
        "con": dict(conectores), "n": puntos or sum(conectores.values()) or 1,
        "h24": h24,
    }


def main():
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "electrolineras.xml"
        bajar(xml)
        print(f"Descargado: {xml.stat().st_size / 1e6:.1f} MB", file=sys.stderr)
        sitios, etiquetas = [], Counter()
        for _, el in ET.iterparse(xml, events=("end",)):
            nombre = ln(el.tag)
            etiquetas[nombre] += 1
            if nombre == "energyInfrastructureSite":
                s = sitio(el, len(sitios))
                if s:
                    sitios.append(s)
                el.clear()
    print(f"{len(sitios)} sitios · con potencia: {sum(1 for s in sitios if s['kw'])} · "
          f"con conectores: {sum(1 for s in sitios if s['con'])} · con operador: {sum(1 for s in sitios if s['op'])} · "
          f"24 h: {sum(1 for s in sitios if s['h24'])}")
    if len(sitios) < MIN_SITIOS or not any(s["kw"] for s in sitios):
        print("Etiquetas más frecuentes (pégalas si hay que ajustar el lector):", file=sys.stderr)
        print(", ".join(f"{k}={v}" for k, v in etiquetas.most_common(60)), file=sys.stderr)
        sys.exit("Formato inesperado: no se publica cargadores.json")
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps({"fecha": datetime.now(timezone.utc).isoformat(timespec="minutes"), "cargadores": sitios},
                                 ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
