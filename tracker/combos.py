"""Cálculo de combinaciones (ida + interno + vuelta) — misma lógica que la app web."""
from datetime import date

RUTAS = {
    "A": {"nombre": "Sídney primero", "tramos": ["MAD-SYD", "SYD-CNS", "CNS-MAD"]},
    "B": {"nombre": "Cairns primero", "tramos": ["MAD-CNS", "CNS-SYD", "SYD-MAD"]},
}


def d(s):
    return date.fromisoformat(s[:10])


def calcular(legs, cfg):
    """Devuelve todas las combinaciones válidas, ordenadas por total."""
    dmin, dmax = cfg["dias_minimos"], cfg["dias_maximos"]
    nmin = cfg.get("noches_minimas_por_ciudad", 1)
    maleta = cfg["maleta_vuelo_interno_eur"]
    noche = cfg["estancia_por_noche_eur"]
    mes = cfg.get("mes_prioritario", "2027-08")
    limite = cfg["vuelta"]["hasta"]
    combos = []
    for rk, ruta in RUTAS.items():
        t1, t2, t3 = (legs.get(t, {}) for t in ruta["tramos"])
        for f1 in t1.values():
            for o1 in f1.get("options", []):
                salida = d(o1["dep"])
                if o1["dep"][:10] < cfg["ida"]["desde"]:
                    continue
                a1 = d(o1["arr"])
                for f2 in t2.values():
                    for o2 in f2.get("options", []):
                        if (d(o2["dep"]) - a1).days < nmin:
                            continue
                        a2 = d(o2["arr"])
                        if (a2 - salida).days + nmin >= dmax:
                            continue
                        for fecha, f3 in t3.items():
                            if not nmin <= (d(fecha) - a2).days < dmax:
                                continue
                            for o3 in f3.get("options", []):
                                if o3["arr"][:10] > limite:
                                    continue
                                dv = d(o3["dep"])
                                if (dv - a2).days < nmin:
                                    continue
                                dias = (d(o3["arr"]) - d(o1["dep"])).days + 1
                                if not dmin <= dias <= dmax:
                                    continue
                                noches = (dv - a1).days
                                vuelos = o1["price"] + o2["price"] + maleta + o3["price"]
                                combos.append({
                                    "prioridad": 0 if o1["dep"].startswith(mes) and o3["arr"].startswith(mes) else 1,
                                    "ruta": rk,
                                    "nombre": ruta["nombre"],
                                    "tramos": [o1, o2, o3],
                                    "dias": dias,
                                    "noches": noches,
                                    "vuelos": vuelos,
                                    "total": vuelos + noche * noches,
                                    "minutos": sum(o.get("dur") or 30 * 60 for o in (o1, o2, o3)),
                                })
    combos.sort(key=lambda c: (c["prioridad"], c["total"], c["ruta"], c["minutos"]))
    return combos


def elegir(combos, cfg):
    """MÁS BARATA y RECOMENDADA (menos horas dentro del extra aceptado)."""
    if not combos:
        return None, None
    barata = combos[0]
    tope = barata["total"] + cfg["extra_por_menos_horas_eur"]
    candidatas = [c for c in combos if c["prioridad"] == barata["prioridad"] and c["total"] <= tope]
    recomendada = min(candidatas, key=lambda c: (c["minutos"], c["total"]))
    return recomendada, barata


def clave(c):
    """Identificador estable de una combinación (fechas + vuelos)."""
    return "|".join(f'{o["leg"]}@{o["dep"]}@{o["airlines"]}' for o in c["tramos"])
