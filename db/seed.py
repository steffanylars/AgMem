"""Seed the cluster with a realistic multi-country logistics dataset.

  * fleet (vehicles) for the MILP gate
  * shipments across GT / AR / UY
  * a queue of pending dispatch_tasks (for the concurrency proof)
  * ~40 historical incidents -> memory_events (episodic) + semantic_facts
    (semantic, embedded with Titan / offline hashing)

Idempotent: truncates the seeded tables first.

Usage:  uv run python -m db.seed
"""

from __future__ import annotations

import json
import sys

from app.bedrock import embed
from app.config import settings
from app.db import connection, to_vec

# (country, subject, importance, fact) — realistic LatAm logistics incidents.
INCIDENTS: list[tuple[str, str, float, str]] = [
    ("GT", "ruta CA-1", 0.9, "Derrumbe en ruta CA-1 cerca de Chimaltenango; desvío por RN-14 agregó 3h al tránsito hacia Quetzaltenango."),
    ("GT", "ruta a Quetzaltenango", 0.85, "Inundación en el tramo a Quetzaltenango por lluvias intensas; se priorizó salida nocturna para evitar el pico de tráfico."),
    ("GT", "aduana Pedro de Alvarado", 0.8, "Retraso de 6h en aduana Pedro de Alvarado por inspección fitosanitaria de carga perecedera."),
    ("GT", "Ciudad de Guatemala", 0.7, "Manifestación en el Centro Histórico bloqueó la 6a avenida; reparto urbano reprogramado a la tarde."),
    ("GT", "ruta CA-9", 0.75, "Accidente de tráiler en CA-9 hacia Puerto Barrios; carril cerrado 4h, se usó ruta alterna por Morales."),
    ("GT", "Petén", 0.6, "Camino de terracería a Flores intransitable en época lluviosa; se cambió a vehículo 4x4 para última milla."),
    ("GT", "combustible", 0.65, "Escasez temporal de diésel en Huehuetenango; se reabasteció en Quetzaltenango antes de subir a la sierra."),
    ("GT", "Chimaltenango", 0.7, "Neblina densa en el altiplano de Chimaltenango al amanecer redujo velocidad segura; salidas retrasadas 1h."),
    ("GT", "puerto Quetzal", 0.8, "Congestión en Puerto Quetzal por arribo simultáneo de buques; contenedores liberados con 8h de demora."),
    ("GT", "frontera El Carmen", 0.7, "Paro de transportistas en frontera El Carmen con México; cruce suspendido medio día."),
    ("GT", "Escuintla", 0.55, "Bache severo en km 58 rumbo a Escuintla dañó suspensión; se activó unidad de respaldo."),
    ("GT", "Cobán", 0.6, "Cierre por reparación de puente en la ruta a Cobán; desvío añadió 90 minutos."),
    ("AR", "ruta 9", 0.85, "Corte de la Ruta Nacional 9 por piquete a la altura de Rosario; se reprogramó envío a Córdoba por Autopista 9 alternativa."),
    ("AR", "aduana Ezeiza", 0.8, "Demora en aduana de Ezeiza por huelga parcial de personal; despacho de importación diferido 5h."),
    ("AR", "Buenos Aires", 0.7, "Paro de camioneros en el AMBA; reparto en CABA limitado a media jornada."),
    ("AR", "Mendoza", 0.75, "Viento zonda intenso en Mendoza obligó a suspender tránsito de camiones altos por seguridad."),
    ("AR", "paso Cristo Redentor", 0.9, "Cierre del paso Cristo Redentor a Chile por nieve; carga a exportación retenida 2 días en Uspallata."),
    ("AR", "ruta 14", 0.7, "Inundación en Ruta 14 mesopotámica cerca de Gualeguaychú; desvío por Ruta 12 sumó 2h."),
    ("AR", "Córdoba", 0.6, "Granizo en Córdoba capital dañó lonas de dos unidades; se recompuso carga en depósito local."),
    ("AR", "combustible", 0.65, "Faltante de gasoil en estaciones de Santa Fe durante fin de semana largo; se cargó reserva en Rosario."),
    ("AR", "Bariloche", 0.7, "Nevada fuerte en la ruta a Bariloche exigió cadenas; entregas al sur demoradas un día."),
    ("AR", "Tucumán", 0.55, "Corte de ruta por protesta social en Tucumán; se adelantó reparto matutino antes del bloqueo."),
    ("AR", "puerto Buenos Aires", 0.8, "Congestión en terminales de Puerto Nuevo por asamblea gremial; retiro de contenedores con 10h de espera."),
    ("AR", "Neuquén", 0.6, "Ruta de Vaca Muerta con tránsito pesado intenso; ventanas de entrega ampliadas para camiones de reparto."),
    ("UY", "ruta 1", 0.8, "Obras en Ruta 1 entre Montevideo y Colonia redujeron a un carril; tránsito lento sumó 2h."),
    ("UY", "aduana Chuy", 0.75, "Cola prolongada en frontera de Chuy con Brasil por control reforzado; cruce demorado 4h."),
    ("UY", "Montevideo", 0.7, "Paro parcial en el puerto de Montevideo; operativa de contenedores reducida durante la mañana."),
    ("UY", "ruta 5", 0.7, "Reparación de puente sobre Ruta 5 hacia Tacuarembó; paso alternado con esperas de hasta 40 min."),
    ("UY", "temporal", 0.8, "Temporal de viento y lluvia en la costa afectó rutas al este; se suspendieron salidas a Punta del Este medio día."),
    ("UY", "Colonia", 0.6, "Ferry a Buenos Aires desde Colonia cancelado por marejada; carga urgente reruteada por Fray Bentos."),
    ("UY", "Rivera", 0.6, "Corte breve en frontera de Rivera por operativo aduanero; cruce normalizado en la tarde."),
    ("UY", "combustible", 0.55, "Aumento de precio de gasoil en Uruguay ajustó el costeo de rutas largas al norte."),
    ("UY", "Punta del Este", 0.65, "Alta demanda de reparto en temporada en Punta del Este saturó ventanas de entrega vespertinas."),
    ("UY", "ruta 3", 0.6, "Animales sueltos en Ruta 3 rumbo a Salto generaron reducción de velocidad nocturna."),
    ("GT", "clima huracán", 0.9, "Alerta por depresión tropical en el Caribe guatemalteco; se adelantaron entregas críticas antes del cierre de carreteras."),
    ("AR", "ruta 40", 0.7, "Tramo de Ruta 40 en la Patagonia con ripio y viento; se asignó unidad reforzada para carga frágil."),
    ("UY", "Salto", 0.55, "Crecida del río Uruguay cerca de Salto afectó accesos ribereños; se replanificó reparto rural."),
    ("GT", "Sololá", 0.65, "Bloqueo comunitario en Sololá sobre la Interamericana; se negoció paso humanitario para medicamentos."),
    ("AR", "La Plata", 0.55, "Sudestada en La Plata anegó calles; reparto de última milla pospuesto unas horas."),
    ("UY", "Paysandú", 0.6, "Obras viales en acceso a Paysandú por Ruta 3; se recomendó salida temprana para evitar demoras."),
]


def _clear() -> None:
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "TRUNCATE semantic_facts, memory_events, dispatch_tasks, "
            "shipments, scratch_memory, vehicles CASCADE;"
        )


def _seed_vehicles(cur) -> None:
    rows = []
    fleet = {"GT": 4, "AR": 5, "UY": 3}
    for country, n in fleet.items():
        for i in range(1, n + 1):
            cap = 600 + 100 * (i % 4)
            rows.append((country, f"{country}-{1000 + i}", float(cap), 8.0, 18.0 + i))
    cur.executemany(
        "INSERT INTO vehicles (country, plate, capacity_kg, max_hours, hourly_cost) "
        "VALUES (%s,%s,%s,%s,%s)",
        rows,
    )


def _seed_shipments_and_tasks(cur) -> None:
    dests = {
        "GT": ["Quetzaltenango", "Cobán", "Escuintla", "Flores", "Huehuetenango"],
        "AR": ["Córdoba", "Rosario", "Mendoza", "Bariloche", "Tucumán"],
        "UY": ["Colonia", "Punta del Este", "Tacuarembó", "Salto", "Rivera"],
    }
    origins = {"GT": "Ciudad de Guatemala", "AR": "Buenos Aires", "UY": "Montevideo"}
    task_rows = []
    for country, ds in dests.items():
        for i in range(10):
            dest = ds[i % len(ds)]
            weight = 20.0 + 15.0 * (i % 5)
            priority = 1 + (i % 3)
            cur.execute(
                "INSERT INTO shipments (country, origin, destination, status, priority, weight_kg, due_by) "
                "VALUES (%s,%s,%s,'pending',%s,%s, now() + (%s || ' hours')::INTERVAL) RETURNING id",
                (country, origins[country], dest, priority, weight, 4 + i),
            )
            shipment_id = cur.fetchone()["id"]
            # one pending dispatch task per shipment -> fuels the concurrency demo
            task_rows.append(
                (
                    str(shipment_id),
                    "dispatch",
                    json.dumps({"country": country, "destination": dest, "weight_kg": weight}),
                )
            )
    cur.executemany(
        "INSERT INTO dispatch_tasks (shipment_id, kind, status, payload) "
        "VALUES (%s,%s,'pending',%s)",
        task_rows,
    )


def _seed_memory(cur) -> None:
    for country, subject, importance, fact in INCIDENTS:
        cur.execute(
            "INSERT INTO memory_events (country, actor, event_type, content, meta) "
            "VALUES (%s,'system','incident',%s,%s) RETURNING id",
            (country, fact, json.dumps({"subject": subject})),
        )
        event_id = cur.fetchone()["id"]
        vec = to_vec(embed(fact))
        cur.execute(
            "INSERT INTO semantic_facts "
            "(country, subject, fact, embedding, source_event, importance) "
            "VALUES (%s,%s,%s,%s::VECTOR,%s,%s)",
            (country, subject, fact, vec, str(event_id), importance),
        )


def main() -> int:
    mode = "offline hashing" if settings.offline_mode else settings.bedrock_embed_model
    print(f"• embeddings: {mode} ({settings.embed_dims} dims)")
    _clear()
    with connection() as conn, conn.cursor() as cur:
        _seed_vehicles(cur)
        _seed_shipments_and_tasks(cur)
        _seed_memory(cur)
    with connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM shipments")
        n_ship = cur.fetchone()["n"]
        cur.execute("SELECT count(*) AS n FROM dispatch_tasks WHERE status='pending'")
        n_tasks = cur.fetchone()["n"]
        cur.execute("SELECT count(*) AS n FROM semantic_facts WHERE invalid_at IS NULL")
        n_facts = cur.fetchone()["n"]
        cur.execute("SELECT count(*) AS n FROM vehicles")
        n_veh = cur.fetchone()["n"]
    print(f"• shipments={n_ship}  pending_tasks={n_tasks}  active_facts={n_facts}  vehicles={n_veh}")
    print("seed: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
