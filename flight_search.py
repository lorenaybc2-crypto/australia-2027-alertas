
import os
import requests

API_URL = "https://api.parallel.ai/v1/flights/search"

def buscar_vuelos():
    api_key = os.environ["PARALLEL_API_KEY"]

    parametros = {
        "origins": ["ALC", "MAD"],
        "destinations": ["SYD", "CNS"],
        "departure_date": "2027-08-01",
        "adults": 2,
        "cabin": "economy",
        "currency": "EUR",
        "max_duration_minutes": 1800,
        "sort": "price",
        "advanced_settings": {
            "max_results": 10
        }
    }

    respuesta = requests.post(
        API_URL,
        headers={
            "x-api-key": api_key,
            "Content-Type": "application/json"
        },
        json=parametros,
        timeout=90
    )

    respuesta.raise_for_status()
    datos = respuesta.json()

    resultados = datos.get("results", [])

    print(f"Resultados encontrados: {len(resultados)}")

    for numero, vuelo in enumerate(resultados, 1):
        tramo = vuelo["outbound"]

        print("-" * 50)
        print(f"OPCIÓN {numero}")
        print(
            f"Ruta: {tramo.get('departure_airport')} "
            f"-> {tramo.get('arrival_airport')}"
        )
        print(f"Salida: {tramo.get('departure_time')}")
        print(f"Llegada: {tramo.get('arrival_time')}")
        print(f"Duración: {tramo.get('duration_minutes')} minutos")
        print(f"Escalas: {tramo.get('stops')}")

        precio = vuelo.get("price")
        print(f"Precio total para dos: {precio} EUR"
              if precio is not None else "Precio no disponible")

        print(f"Reserva: {vuelo.get('url')}")

if __name__ == "__main__":
    buscar_vuelos()


