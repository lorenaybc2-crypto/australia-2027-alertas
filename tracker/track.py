"""Rastreador diario de vuelos Australia 2027.

Consulta Google Flights (solo ida, EUR, 1 adulto) para cada día de la ventana,
calcula la combinación MÁS BARATA y la RECOMENDADA, guarda los datos para la app
y avisa por Telegram si hay cambios relevantes.

Uso:
  python tracker/track.py                 # consulta normal
  python tracker/track.py --test-telegram # solo envía un mensaje de prueba
  python tracker/track.py --dry-run       # consulta pero no envía Telegram
"""
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
from combos import RUTAS, calcular, clave, elegir  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MAD_TZ = ZoneInfo("Europe/Madrid")
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]

try:
    import airportsdata
    AIRPORTS = airportsdata.load("IATA")
except Exception:  # pragma: no cover
    AIRPORTS = {}


# ───────────────────────── utilidades ─────────────────────────
def load(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def save(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def eur(n):
    return f"{round(n):,}".replace(",", ".") + " €"


def fecha_corta(iso):
    dt = datetime.fromisoformat(iso)
    return f"{dt.day} {MESES[dt.month - 1]} {dt:%H:%M}"


def rango(desde, hasta):
    a, b = date.fromisoformat(desde), date.fromisoformat(hasta)
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


# ───────────────────────── consulta a Google Flights ─────────────────────────
def duracion_total(segs, fallback):
    """Minutos puerta a puerta usando la zona horaria de cada aeropuerto."""
    try:
        f, l = segs[0], segs[-1]
        tz1 = ZoneInfo(AIRPORTS[f["from"]]["tz"])
        tz2 = ZoneInfo(AIRPORTS[l["to"]]["tz"])
        t1 = datetime.fromisoformat(f["dep"]).replace(tzinfo=tz1)
        t2 = datetime.fromisoformat(l["arr"]).replace(tzinfo=tz2)
        mins = int((t2 - t1).total_seconds() // 60)
        if mins > 0:
            return mins
    except Exception:
        pass
    return fallback


def parse_google(html):
    """Lee los vuelos del HTML de Google Flights (incluye duración total)."""
    from selectolax.lexbor import LexborHTMLParser

    script = LexborHTMLParser(html).css_first(r"script.ds\:1")
    if script is None:
        raise RuntimeError("Google no devolvió resultados (posible bloqueo o cambio de formato)")
    js = script.text()
    data = js.split("data:", 1)[1].rsplit(",", 1)[0]
    if data.endswith("errorHasStatus: true"):
        return []
    payload = json.loads(data)
    names = {code: name for code, name in (payload[7][1][1] or [])}
    out = []
    for k in (payload[3][0] or []) if payload[3] else []:
        fl = k[0]
        try:
            price = k[1][0][1]
        except Exception:
            continue
        segs = []
        for s in fl[2]:
            def t(v):
                v = [*(v or []), None, None]
                return f"{v[0] or 0:02d}:{v[1] or 0:02d}"
            segs.append({
                "from": s[3], "to": s[6],
                "dep": "%04d-%02d-%02dT%s" % (*s[20], t(s[8])),
                "arr": "%04d-%02d-%02dT%s" % (*s[21], t(s[10])),
                "dur": s[11],
            })
        if not segs or price is None:
            continue
        raw_total = fl[9] if len(fl) > 9 and isinstance(fl[9], int) else sum(x["dur"] or 0 for x in segs)
        airlines = [names.get(a, a) for a in (fl[1] or [])] if isinstance(fl[1], list) else [str(fl[1])]
        out.append({
            "price": int(price),
            "airlines": ", ".join(dict.fromkeys(airlines)),
            "dep": segs[0]["dep"],
            "arr": segs[-1]["arr"],
            "dur": duracion_total(segs, raw_total),
            "stops": len(segs) - 1,
            "via": [x["to"] for x in segs[:-1]],
        })
    return out


def consulta_google(origen, destino, dia):
    from fast_flights import FlightQuery, Passengers, create_query, fetch_flights_html

    q = create_query(
        flights=[FlightQuery(date=dia, from_airport=origen, to_airport=destino)],
        trip="one-way", seat="economy", passengers=Passengers(adults=1),
        language="es", currency="EUR",
    )
    return parse_google(fetch_flights_html(q)), q.url()


def consulta_parallel(origen, destino, dia):
    """Alternativa con la API de vuelos de Parallel (PARALLEL_API_KEY)."""
    key = os.environ.get("PARALLEL_API_KEY")
    if not key:
        raise RuntimeError("sin PARALLEL_API_KEY")
    from parallel import Parallel

    res = Parallel(api_key=key, timeout=30, max_retries=0).flights.search(
        origins=[origen], destinations=[destino], departure_date=dia,
        adults=1, cabin="economy", currency="EUR", sort="price",
        advanced_settings={"max_results": 15},
    )
    out = []
    for it in res.results:
        leg = it.outbound
        if leg is None or it.price is None or not leg.segments:
            continue
        segs = [{"from": s.departure_airport, "to": s.arrival_airport,
                 "dep": s.departure_time.replace(" ", "T"), "arr": s.arrival_time.replace(" ", "T")}
                for s in leg.segments]
        out.append({
            "price": int(round(it.price)),
            "airlines": ", ".join(dict.fromkeys(s.airline for s in leg.segments)),
            "dep": leg.departure_time.replace(" ", "T")[:16],
            "arr": leg.arrival_time.replace(" ", "T")[:16],
            "dur": leg.duration_minutes or duracion_total(segs, None),
            "stops": leg.stops,
            "via": [s.arrival_airport for s in leg.segments[:-1]],
            "book": it.url,
        })
    url = f"https://www.google.com/travel/flights?q=Flights%20to%20{destino}%20from%20{origen}%20on%20{dia}%20oneway&curr=EUR&hl=es"
    return out, url


def cupo_gratis(cuenta):
    if (str(cuenta.get("account_status", "")).lower() != "active"
            or float(cuenta.get("plan_monthly_price", -1)) != 0
            or not 0 < int(cuenta.get("searches_per_month", 0)) <= 250):
        return 0
    return max(0, min(
        int(cuenta["plan_searches_left"]),
        int(cuenta["total_searches_left"]),
        250 - int(cuenta["this_month_usage"]),
        min(50, int(cuenta["account_rate_limit_per_hour"])) - int(cuenta["this_hour_searches"])
    ))


def saldo_serpapi():
    key = os.environ.get("SERPAPI_KEY", "").strip()
    if not key:
        raise SystemExit("Falta SERPAPI_KEY")
    try:
        params = urllib.parse.urlencode({"api_key": key})
        with urllib.request.urlopen("https://serpapi.com/account.json?" + params, timeout=20) as r:
            return cupo_gratis(json.load(r))
    except Exception:
        raise SystemExit("No se pudo verificar el plan gratuito. No se harán búsquedas.") from None


def completar_serpapi(tareas, anterior, mes, legs, pendientes, intentadas, max_min, hoy, inicio):
    def falta(t):
        dato = anterior.get("legs", {}).get(t[0], {}).get(t[1], {})
        return not dato.get("options") and not dato.get("serpapi_lote")
    huecos = [t for t in tareas if falta(t)]
    # Agrupar los seis sentidos por día. Toda la ventana de agosto va primero.
    huecos.sort(key=lambda t: (not t[1].startswith(mes), t[1], t[0]))
    if not huecos:
        print("No quedan huecos pendientes de intentar.")
        return
    limite = min(len(huecos), saldo_serpapi())
    print(f"Pendientes {len(huecos)}. Máximo de esta tanda {limite}.", flush=True)
    fallos = 0
    for leg, dia in huecos[:limite]:
        if time.monotonic() - inicio > 1200 or fallos >= 3:
            break
        o, d = leg.split("-")
        intentadas.add((leg, dia))
        try:
            res, url = consulta_serpapi(o, d, dia)
            dato = resultado(res, url, "SerpApi", leg, max_min, hoy)
            if dato["options"]:
                legs[leg][dia] = dato
                pendientes.remove((leg, dia))
            print(leg, dia, len(dato["options"]), "tarifas válidas", flush=True)
            fallos = 0
        except urllib.error.HTTPError as ex:
            print("SerpApi HTTP", ex.code, flush=True)
            if ex.code in (401, 402, 403, 429):
                intentadas.discard((leg, dia))
                break
            fallos += 1
        except Exception as ex:
            print(leg, dia, type(ex).__name__, flush=True)
            fallos += 1




def consulta_serpapi(origen, destino, dia):
    """Alternativa opcional (SERPAPI_KEY). Plan gratuito: unas 250 búsquedas/mes."""
    key = os.environ.get("SERPAPI_KEY")
    if not key:
        raise RuntimeError("sin SERPAPI_KEY")
    params = urllib.parse.urlencode({
        "engine": "google_flights", "departure_id": origen, "arrival_id": destino,
        "outbound_date": dia, "type": 2, "currency": "EUR", "hl": "es", "gl": "es", "max_duration": 1799, "api_key": key.strip(),
    })
    with urllib.request.urlopen(f"https://serpapi.com/search.json?{params}", timeout=60) as r:
        js = json.load(r)
    out = []
    if js.get("error"):
        raise ValueError("Respuesta sin resultados")
    for f in js.get("best_flights", []) + js.get("other_flights", []):
        segs = f.get("flights") or []
        if not segs or not f.get("price") or segs[0]["departure_airport"]["time"][:10] != dia:
            continue
        out.append({
            "price": int(f["price"]),
            "airlines": ", ".join(dict.fromkeys(s.get("airline", "") for s in segs)),
            "dep": segs[0]["departure_airport"]["time"].replace(" ", "T"),
            "arr": segs[-1]["arrival_airport"]["time"].replace(" ", "T"),
            "dur": f.get("total_duration"),
            "stops": len(segs) - 1,
            "via": [s["arrival_airport"]["id"] for s in segs[:-1]],
        })
    url = f"https://www.google.com/travel/flights?q=Flights%20to%20{destino}%20from%20{origen}%20on%20{dia}%20oneway&curr=EUR&hl=es"
    return out, url


def podar(opts, max_min):
    """Quita vuelos ≥ límite de horas y deja los más útiles (baratos y rápidos)."""
    ok = [o for o in opts if o["dur"] and o["dur"] < max_min]
    ok.sort(key=lambda o: (o["price"], o["dur"]))
    keep, best_dur = [], 10 ** 9
    for o in ok:  # frontera precio/duración
        if o["dur"] < best_dur:
            keep.append(o)
            best_dur = o["dur"]
    for o in ok[:5]:
        if o not in keep:
            keep.append(o)
    keep.sort(key=lambda o: (o["price"], o["dur"]))
    return keep[:8], len(opts) - len(ok)


def plan_consultas(cfg):
    ida, vuelta = rango(**cfg["ida"]), rango(**cfg["vuelta"])
    internos = rango(
        cfg["ida"]["desde"],
        cfg["vuelta"]["hasta"],
    )
    plan = {"MAD-SYD": ida, "MAD-CNS": ida, "CNS-MAD": vuelta, "SYD-MAD": vuelta,
            "SYD-CNS": internos, "CNS-SYD": internos}
    return [(leg, dia) for leg, dias in plan.items() for dia in dias]


def resultado(res, url, fuente, leg, max_min, hoy):
    opts, descartados = podar(res, max_min)
    for x in opts:
        x["leg"] = leg
    return {"status": "ok", "source": fuente, "url": url, "fecha": hoy,
            "descartados_30h": descartados, "options": opts}


def prioridad(tareas, anterior, mes="2027-08"):
    """Cubrir huecos, después rotar tarifas por antigüedad. Agosto tiene prioridad."""
    def orden(t):
        tramo, dia = t
        dato = anterior.get("legs", {}).get(tramo, {}).get(dia, {})
        ultima = dato.get("intento") or dato.get("fecha") or "0000-00-00"
        # Una fecha fallida no debe impedir que se prueben fechas todavía sin consultar.
        return (ultima, dia, tramo)
    grupos = [[], []]
    for t in tareas:
        dato = anterior.get("legs", {}).get(t[0], {}).get(t[1], {})
        grupos[int(bool(dato.get("options")))].append(t)
    plan = []
    for grupo in grupos:
        centro = sorted((t for t in grupo if t[1].startswith(mes)), key=orden)
        resto = sorted((t for t in grupo if not t[1].startswith(mes)), key=orden)
        for i in range(max((len(centro)+3)//4, len(resto))):
            plan.extend(centro[4*i:4*i+4])
            plan.extend(resto[i:i+1])
    return plan


def consultar_todo(cfg, anterior):
    """1) Google (gratis), despacio y de uno en uno.
    2) Parallel solo para lo que falte, con tope diario (30 → el saldo dura unos 4 meses).
    3) Lo que siga sin precio conserva el último conocido (marcado con su fecha)."""
    hoy = datetime.now(MAD_TZ).date().isoformat()
    marca = datetime.now(MAD_TZ).isoformat(timespec="minutes")
    max_min = cfg["max_horas_por_trayecto"] * 60
    mes = cfg.get("mes_prioritario", "2027-08")
    tareas = prioridad(plan_consultas(cfg), anterior, mes)
    intentadas = set()
    inicio = time.monotonic()
    legs = {leg: {} for leg, _ in tareas}
    fuentes = cfg.get("fuentes", ["google", "parallel"])
    print(f"{len(tareas)} tramos · fuentes: {', '.join(fuentes)}", flush=True)

    pendientes = list(tareas)
    if "google" in fuentes:
        seguidos, limite = 0, cfg.get("google_fallos_para_parar", 8)
        for leg, dia in tareas:
            # Reservar tiempo para la fuente secundaria, los cálculos y el guardado.
            if time.monotonic() - inicio >= 18 * 60:
                break
            intentadas.add((leg, dia))
            o, d = leg.split("-")
            try:
                res, url = consulta_google(o, d, dia)
                legs[leg][dia] = resultado(res, url, "Google Flights", leg, max_min, hoy)
                if not legs[leg][dia]["options"]:
                    raise ValueError("Sin vuelo compatible")
                pendientes.remove((leg, dia))
                seguidos = 0
                print(f"  ✓ {leg} {dia} [Google]: mín. {legs[leg][dia]['options'][0]['price'] if legs[leg][dia]['options'] else '—'} €", flush=True)
            except Exception as e:
                seguidos += 1
                print(f"  ✗ {leg} {dia} [Google]: {type(e).__name__}: {str(e)[:120]}", flush=True)
                if seguidos >= limite:
                    print(f"  ⚠ Google falla {limite} veces seguidas: se deja para mañana.", flush=True)
                    break
                time.sleep(random.uniform(6, 10))
                continue
            time.sleep(random.uniform(3, 6))

    if "parallel" in fuentes and os.environ.get("PARALLEL_API_KEY") and pendientes:
        tope = int(cfg.get("parallel_max_consultas_dia", 30))
        usadas = 0
        for leg, dia in prioridad(pendientes, anterior, mes):
            if usadas >= tope or time.monotonic() - inicio >= 26 * 60:
                break
            o, d = leg.split("-")
            intentadas.add((leg, dia))
            usadas += 1
            try:
                res, url = consulta_parallel(o, d, dia)
                legs[leg][dia] = resultado(res, url, "Parallel", leg, max_min, hoy)
                if not legs[leg][dia]["options"]:
                    continue
                pendientes.remove((leg, dia))
                print(f"  ✓ {leg} {dia} [Parallel]: mín. {legs[leg][dia]['options'][0]['price'] if legs[leg][dia]['options'] else '—'} €", flush=True)
            except Exception as e:
                print(f"  ✗ {leg} {dia} [Parallel]: {type(e).__name__}: {str(e)[:120]}", flush=True)
        print(f"  Parallel: {usadas} consultas usadas hoy (tope {tope}).", flush=True)

    if fuentes == ["serpapi"]:
        completar_serpapi(tareas, anterior, mes, legs, pendientes, intentadas, max_min, hoy, inicio)

    for leg, dia in tareas:
        if (leg, dia) not in pendientes:
            legs[leg][dia]["consultado"] = marca
    frescos = len(tareas) - len(pendientes)
    for leg, dia in pendientes:  # conservar el último precio conocido
        viejo = anterior.get("legs", {}).get(leg, {}).get(dia)
        if viejo and viejo.get("options"):
            legs[leg][dia] = {**viejo, "antiguo": viejo.get("fecha") != hoy}
        else:
            legs[leg][dia] = {"status": "error", "error": "sin precio todavía", "options": [], "intento": (viejo or {}).get("intento", "0000-00-00")}
    for leg, dia in pendientes:
        viejo = anterior.get("legs", {}).get(leg, {}).get(dia, {})
        if viejo.get("serpapi_lote") or (fuentes == ["serpapi"] and (leg,dia) in intentadas):
            legs[leg][dia]["serpapi_lote"] = True
    for leg, dia in intentadas:
        legs[leg][dia]["intento"] = marca
    for leg, dia in tareas:
        legs[leg][dia]["intentada"] = (leg, dia) in intentadas
    for leg in legs:
        legs[leg] = dict(sorted(legs[leg].items()))
    sin_datos = sum(1 for v in legs.values() for x in v.values() if not x.get("options"))
    print(f"Precios nuevos hoy: {frescos}/{len(tareas)} · con precio anterior: {len(pendientes) - sin_datos} · sin datos: {sin_datos}", flush=True)
    return legs, frescos, len(tareas)


# ───────────────────────── Telegram ─────────────────────────
def telegram(texto):
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not token:
        print("Telegram no configurado (falta TELEGRAM_BOT_TOKEN). Mensaje:\n" + texto)
        return False
    if not chat:
        try:
            with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates", timeout=30) as r:
                ups = json.load(r).get("result", [])
            ids = {str(u.get("message", {}).get("chat", {}).get("id")) for u in ups if u.get("message")}
            print("Falta TELEGRAM_CHAT_ID. Chat IDs encontrados (escríbele algo al bot primero):", ids or "ninguno")
        except Exception as e:
            print("No se pudo leer getUpdates:", e)
        return False
    body = urllib.parse.urlencode({"chat_id": chat, "text": texto, "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", body, timeout=30) as r:
            return json.load(r).get("ok", False)
    except Exception as e:
        print("Error enviando Telegram:", e)
        return False


def describir(c, titulo, cfg):
    lineas = [f"<b>{titulo}</b> · {c['nombre']} · {c['dias']} días / {c['noches']} noches"]
    for i, o in enumerate(c["tramos"]):
        extra = f" +{cfg['maleta_vuelo_interno_eur']} maleta" if i == 1 else ""
        h, m = divmod(o.get("dur") or 0, 60)
        lineas.append(f"• {o['leg'].replace('-', '→')} {fecha_corta(o['dep'])}→{fecha_corta(o['arr'])} "
                      f"({h}h{m:02d}) · {o['airlines']} · {eur(o['price'])}{extra}")
    return "\n".join(lineas)


def resumen(c, cfg):
    return {
        "clave": clave(c), "nombre": c["nombre"], "ruta": c["ruta"], "dias": c["dias"], "noches": c["noches"],
        "vuelos": c["vuelos"], "total": c["total"], "minutos": c["minutos"],
        "total_viaje": c["vuelos"] + cfg["gastos_destino_y_fijos_eur"], "tramos": c["tramos"],
    }


def cambios(nombre, nuevo, viejo, cfg):
    """Lista de motivos de alerta para una combinación."""
    motivos = []
    if not viejo:
        return motivos
    dif = nuevo["total"] - viejo["total"]
    pct = dif / viejo["total"] * 100 if viejo["total"] else 0
    if abs(pct) >= cfg["alerta_porcentaje"] or abs(dif) >= cfg["alerta_euros"]:
        signo = "+" if dif >= 0 else "−"
        motivos.append(f"{nombre}: {eur(viejo['total'])} → {eur(nuevo['total'])} por persona "
                       f"({signo}{abs(round(dif))} €, {signo}{f'{abs(pct):.1f}'.replace('.', ',')} %)")
    if viejo.get("clave") and viejo["clave"] != nuevo["clave"]:
        motivos.append(f"Cambia la combinación {nombre.lower()}")
    return motivos


# ───────────────────────── principal ─────────────────────────
def main():
    cfg = load(ROOT / "config.json", {})
    hoy = datetime.now(MAD_TZ)
    gratis = "--serpapi-gratis" in sys.argv
    if gratis:
        if hoy.date() > date.fromisoformat(cfg["vuelta"]["hasta"]):
            return
        cfg["fuentes"] = ["serpapi"]
    if "--test-telegram" in sys.argv:
        ok = telegram("✅ <b>Australia 2027</b>: las alertas de Telegram funcionan.")
        print("Enviado" if ok else "No enviado")
        sys.exit(0 if ok else 1)
    dry = "--dry-run" in sys.argv

    mock = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--mock=")), None)
    if mock:
        legs = load(mock, {})
        total = sum(len(v) for v in legs.values())
        frescos = sum(1 for v in legs.values() for x in v.values() if x["status"] == "ok")
    else:
        print("Consultando precios…", flush=True)
        legs, frescos, total = consultar_todo(cfg, load(DATA / "latest.json", {}))
    if gratis and not frescos:
        print("Sin tarifas nuevas. Se conserva el calendario.")
        return
    fallos = total - frescos

    estado = load(DATA / "state.json", {})
    historial = load(DATA / "history.json", [])
    app = cfg.get("url_app") or ""
    pie = f"\n\n<a href=\"{app}\">Abrir la app</a>" if app else ""

    if fallos == total:
        print("Ninguna consulta funcionó.")
        if cfg.get("avisar_si_falla_la_consulta") and not dry:
            telegram("⚠️ <b>Australia 2027</b>: hoy no se pudo consultar ningún precio "
                     "(ni Google ni Parallel respondieron). Siguen valiendo los totales anteriores." + pie)
        latest = load(DATA / "latest.json", {})
        latest["ultimo_intento"] = hoy.isoformat(timespec="minutes")
        latest["ultimo_error"] = "Ninguna consulta funcionó"
        save(DATA / "latest.json", latest)
        sys.exit(0)

    combos = calcular(legs, cfg)
    rec, bar = elegir(combos, cfg)
    if not rec:
        print("No hay combinaciones válidas con los datos de hoy.")
    R = resumen(rec, cfg) if rec else None
    B = resumen(bar, cfg) if bar else None

    # mínimos por día y tramo
    minimos = {leg: {dia: (x["options"][0]["price"] if x["options"] else None)
                     for dia, x in dias.items()} for leg, dias in legs.items()}

    # alertas
    motivos = []
    if R and B:
        motivos += cambios("RECOMENDADA", R, estado.get("recomendada"), cfg)
        motivos += cambios("MÁS BARATA", B, estado.get("mas_barata"), cfg)
        for nombre, c in (("recomendada", R), ("más barata", B)):
            if c["total_viaje"] > cfg["limite_por_persona_eur"]:
                motivos.append(f"El total de la {nombre} (≈{eur(c['total_viaje'])}) supera el límite de "
                               f"{eur(cfg['limite_por_persona_eur'])} por persona")
    aviso_fallos = False  # los tramos no actualizados usan su último precio; solo se avisa si no hay nada nuevo
    enviado = False
    if (motivos or (aviso_fallos and cfg.get("avisar_si_falla_la_consulta"))) and not dry:
        partes = ["✈️ <b>Australia 2027 · aviso de precios</b>"]
        if motivos:
            partes.append("\n".join("• " + m for m in motivos))
        if R:
            partes.append(describir(R, "RECOMENDADA", cfg) +
                          f"\nVuelos {eur(R['vuelos'])} · vuelos+estancia {eur(R['total'])} · viaje ≈{eur(R['total_viaje'])}")
        if B and B["clave"] != R["clave"]:
            partes.append(describir(B, "MÁS BARATA", cfg) +
                          f"\nVuelos {eur(B['vuelos'])} · vuelos+estancia {eur(B['total'])} · viaje ≈{eur(B['total_viaje'])}")
        if aviso_fallos:
            pass
        enviado = telegram("\n\n".join(partes) + pie)

    # guardar
    latest = {
        "actualizado": hoy.isoformat(timespec="minutes"),
        "consultas": total, "fallos": fallos, "nuevos": frescos,
        "intentadas": sum(bool(x.get("intentada")) for v in legs.values() for x in v.values()),
        "sin_precio": sum(not x.get("options") for v in legs.values() for x in v.values()),
        "recomendada": R, "mas_barata": B,
        "top": [resumen(c, cfg) for c in combos[:15]],
        "minimos": minimos, "legs": legs,
        "motivos_alerta": motivos, "alerta_enviada": enviado,
    }
    save(DATA / "latest.json", latest)
    if R and B and not gratis:
        save(DATA / "state.json", {"fecha": hoy.date().isoformat(), "recomendada": R, "mas_barata": B})
        fila = {"fecha": hoy.strftime("%d/%m/%Y"), "rec_vuelos": R["vuelos"], "bar_vuelos": B["vuelos"],
                "rec_total_viaje": R["total_viaje"], "rec_total": R["total"], "bar_total": B["total"]}
        historial = [h for h in historial if h["fecha"] != fila["fecha"]] + [fila]
        save(DATA / "history.json", historial)
    print(f"Hecho. {total - fallos}/{total} consultas OK. Alertas: {motivos or 'ninguna'}")


if __name__ == "__main__":
    main()
