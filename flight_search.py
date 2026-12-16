import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

from parallel import Parallel

client = Parallel(api_key=os.environ["PARALLEL_API_KEY"])

START = date(2027, 7, 31)
END = date(2027, 8, 16)
MIN_DAYS = 10
MAX_DAYS = 14
MAX_DURATION = 30 * 60
ADULTS = 2
MAX_RESULTS = 10


def dates_between(first, last):
    current = first
    while current <= last:
        yield current
        current += timedelta(days=1)


def search_one_way(origins, destinations, travel_date, label):
    try:
        response = client.flights.search(
            origins=origins,
            destinations=destinations,
            departure_date=travel_date.isoformat(),
            adults=ADULTS,
            sort="price",
            advanced_settings={"max_results": MAX_RESULTS},
        )
        flights = []
        for item in response.results:
            leg = item.outbound
            if leg is None or leg.duration_minutes is None:
                continue
            if leg.duration_minutes > MAX_DURATION:
                continue
            dep_date = str(leg.departure_time)[:10]
            flights.append({
                "kind": label,
                "date": dep_date,
                "origin": leg.departure_airport,
                "destination": leg.arrival_airport,
                "duration": leg.duration_minutes,
                "stops": leg.stops,
                "price": item.price,
                "url": item.url,
            })
        return flights, None
    except Exception as exc:
        return [], f"{label} {travel_date}: {type(exc).__name__}: {exc}"


def main():
    outbound_dates = list(dates_between(START, END))
    return_dates = sorted({
        departure + timedelta(days=n)
        for departure in outbound_dates
        for n in range(MIN_DAYS, MAX_DAYS + 1)
    })
    domestic_dates = sorted({
        departure + timedelta(days=n)
        for departure in outbound_dates
        for n in range(3, MAX_DAYS - 2)
    })

    tasks = []
    for day in outbound_dates:
        tasks.append((["ALC", "MAD"], ["SYD", "CNS"], day, "IDA"))
    for day in return_dates:
        tasks.append((["SYD", "CNS"], ["ALC", "MAD"], day, "REGRESO"))
    for day in domestic_dates:
        tasks.append((["SYD"], ["CNS"], day, "INTERNO"))
        tasks.append((["CNS"], ["SYD"], day, "INTERNO"))

    print(f"Consultas previstas: {len(tasks)}")
    all_flights = {"IDA": [], "REGRESO": [], "INTERNO": []}
    errors = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(search_one_way, *task) for task in tasks]
        for future in as_completed(futures):
            flights, error = future.result()
            if error:
                errors.append(error)
            for flight in flights:
                all_flights[flight["kind"]].append(flight)

    print("\nVuelos válidos (máximo 30 horas):")
    for kind, flights in all_flights.items():
        print(f"  {kind}: {len(flights)}")

    combinations = []
    for outbound in all_flights["IDA"]:
        arrival = outbound["destination"]
        other_city = "CNS" if arrival == "SYD" else "SYD"
        out_day = date.fromisoformat(outbound["date"])

        for inbound in all_flights["REGRESO"]:
            if inbound["origin"] != other_city or inbound["price"] is None:
                continue
            back_day = date.fromisoformat(inbound["date"])
            trip_days = (back_day - out_day).days
            if not MIN_DAYS <= trip_days <= MAX_DAYS:
                continue
            if outbound["price"] is None:
                continue

            for domestic in all_flights["INTERNO"]:
                if domestic["origin"] != arrival or domestic["destination"] != other_city:
                    continue
                if domestic["price"] is None:
                    continue
                domestic_day = date.fromisoformat(domestic["date"])
                if not out_day < domestic_day < back_day:
                    continue

                combinations.append({
                    "total": outbound["price"] + domestic["price"] + inbound["price"],
                    "days": trip_days,
                    "outbound": outbound,
                    "domestic": domestic,
                    "inbound": inbound,
                })

    combinations.sort(key=lambda option: option["total"])
    print(f"\nCombinaciones completas encontradas: {len(combinations)}")
    for number, option in enumerate(combinations[:10], 1):
        out = option["outbound"]
        domestic = option["domestic"]
        back = option["inbound"]
        print(f"\nOPCIÓN {number} | Precio mostrado por API (2 adultos): {option['total']}")
        print(f"Duración del viaje: {option['days']} días")
        print(f"IDA: {out['origin']} -> {out['destination']} | {out['date']} | {out['duration']} min | {out['stops']} escalas | {out['price']}")
        print(f"INTERNO: {domestic['origin']} -> {domestic['destination']} | {domestic['date']} | {domestic['duration']} min | {domestic['stops']} escalas | {domestic['price']}")
        print(f"REGRESO: {back['origin']} -> {back['destination']} | {back['date']} | {back['duration']} min | {back['stops']} escalas | {back['price']}")
        print(f"Enlaces: {out['url']} | {domestic['url']} | {back['url']}")

    if not combinations:
        print("\nNo se ha encontrado una combinación completa con precios conocidos.")
        print("Esto no significa que no haya vuelos: puede que alguna consulta no devuelva resultados.")

    if errors:
        print(f"\nConsultas con error: {len(errors)}")
        for error in errors[:10]:
            print(error)


if __name__ == "__main__":
    main()
