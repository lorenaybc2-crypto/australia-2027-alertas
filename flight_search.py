
import os
import json
from datetime import date
from parallel import Parallel

client = Parallel(api_key=os.environ["PARALLEL_API_KEY"])

# Configuración del viaje
ORIGINS = ["ALC", "MAD"]
AUSTRALIA = ["SYD", "CNS"]
ADULTS = 2

def search_route(origin, destination, departure):
    response = client.flights.search(
        origins=[origin],
        destinations=[destination],
        departure_date=departure,
        adults=ADULTS,
        sort="price",
        advanced_settings={"max_results": 10}
    )

    results = []

    for flight in response.results:
        outbound = flight.outbound

        if outbound.duration_minutes > 1800:
            continue

        results.append({
            "origin": origin,
            "destination": destination,
            "date": departure,
            "price": flight.price,
            "duration_minutes": outbound.duration_minutes,
            "stops": outbound.stops,
            "url": flight.url
        })

    return results

if __name__ == "__main__":
    print("Buscador Australia 2027 preparado.")
    print("Orígenes:", ORIGINS)
    print("Destinos:", AUSTRALIA)
    print("Pasajeros:", ADULTS)
