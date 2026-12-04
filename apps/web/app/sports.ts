export const sportNames: Record<string, string> = {
  cycling: "Ciclismo",
  road_cycling: "Ciclismo de ruta",
  road_biking: "Ruta",
  mountain_biking: "MTB",
  running: "Running",
  strength_training: "Fuerza",
  stretching: "Estiramientos",
};

export function sportName(sport: string | null): string {
  return sportNames[sport ?? ""] ?? sport ?? "Otro deporte";
}
