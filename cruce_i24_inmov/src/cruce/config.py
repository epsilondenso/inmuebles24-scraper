"""Umbrales del cruce."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ReglasCruce:
    """Umbrales de las reglas de coincidencia (distancias en metros, similitudes en [0, 1]).

    Reglas, evaluadas en este orden para cada candidato del inventario:

    * ``coord+calle``: distancia <= ``dist_coord_calle_m``, sin conflicto de número y
      (similitud de calle >= ``sim_calle_parcial`` o mismo número).
    * ``calle+numero``: similitud >= ``sim_calle_fuerte`` y mismo número, a <= ``dist_calle_numero_m``
      (o ``dist_calle_numero_aprox_m`` si la coordenada del inventario es aproximada: colonia/municipio).
    * ``calle_sin_numero``: la dirección de ventas no trae número, similitud >= ``sim_calle_fuerte``
      y distancia <= ``dist_calle_sin_numero_m``.
    * ``coord_exacta``: distancia <= ``dist_coord_exacta_m`` con coordenada tomada de la URL y sin
      conflicto de número.

    Hay *conflicto de número* cuando ambas direcciones traen número y ninguno coincide.
    """

    dist_coord_calle_m: float = 150
    dist_calle_numero_m: float = 5_000
    dist_calle_numero_aprox_m: float = 15_000
    dist_calle_sin_numero_m: float = 300
    dist_coord_exacta_m: float = 25
    sim_calle_parcial: float = 0.5
    sim_calle_fuerte: float = 0.75

    @property
    def dist_max_m(self) -> float:
        return max(self.dist_coord_calle_m, self.dist_calle_numero_m, self.dist_calle_numero_aprox_m,
                   self.dist_calle_sin_numero_m, self.dist_coord_exacta_m)
