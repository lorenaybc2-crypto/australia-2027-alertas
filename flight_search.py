
import os
from parallel import Parallel

client = Parallel(api_key=os.environ["PARALLEL_API_KEY"])

def buscar_vuelos():
    print("Consultando vuelos a Australia...")

    resultados = client.flights.search(
        origins=["ALC", "MAD"],
        destinations=["SYD", "CNS"],
        departure_date="2027-08-01",
        adults=2,
        sort="price",
        advanced_settings={"max_results": 10}
    )

    vuelos = resultados.results

    print(f"Vuelos encontrados: {len(vuelos)}")

    for i, vuelo in enumerate(vuelos, 1):
        tramo = vuelo.outbound

        print(f"\nOPCIÓN {i}")
        print(f"Precio para dos: {vuelo.price}")
        print(f"Origen: {tramo.departure_airport}")
        print(f"Destino: {tramo.arrival_airport}")
        print(f"Duración: {tramo.duration_minutes} minutos")
        print(f"Escalas: {tramo.stops}")
        print(f"Enlace: {vuelo.url}")

        if tramo.duration_minutes > 1800:
            print("DESCARTADO: supera las 30 horas")

if __name__ == "__main__":
    buscar_vuelos()
