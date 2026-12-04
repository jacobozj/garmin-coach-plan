"use client";

import { useState } from "react";
import { saveProfile } from "../actions";
import type { AthleteProfile, ProfileSport, TrainingZone } from "../api";

const sports: { value: ProfileSport; label: string }[] = [
  { value: "road_cycling", label: "Ruta" }, { value: "mountain_biking", label: "MTB" },
  { value: "running", label: "Running" }, { value: "strength", label: "Fuerza" },
  { value: "mobility", label: "Movilidad" },
];
const weekdays = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
const metrics = [
  { value: "heart_rate_bpm", label: "Pulso (ppm)" },
  { value: "power_watts", label: "Potencia (W)" },
  { value: "pace_seconds_per_km", label: "Ritmo (s/km)" },
] as const;
const emptyZone: TrainingZone = { sport: "running", metric: "heart_rate_bpm", name: "", minimum: 0, maximum: 1, source: "user_declared", effective_from: null };
const sensors = [
  ["heart_rate", "Sensor de pulso"], ["power_meter", "Potenciómetro"], ["cadence", "Cadencia"],
  ["running_dynamics", "Dinámicas de carrera"], ["sleep_tracking", "Seguimiento de sueño"],
] as const;

export function ProfileForm({ profile }: { profile: AthleteProfile }) {
  const [zones, setZones] = useState(profile.zones);
  const availability = new Map(profile.availability.map((entry) => [entry.weekday, entry]));
  const updateZone = (index: number, change: Partial<TrainingZone>) => setZones((current) => current.map((zone, zoneIndex) => zoneIndex === index ? { ...zone, ...change } : zone));

  return <form className="profile-form" action={saveProfile}>
    <section className="profile-card profile-identity">
      <div className="profile-section-heading"><h2>Base del plan</h2><p>Solo guardamos lo que declaras.</p></div>
      <label>Nombre visible<input name="display_name" defaultValue={profile.display_name ?? ""} maxLength={80} /></label>
      <label>Objetivo<textarea name="goal" defaultValue={profile.goal ?? ""} maxLength={500} rows={4} placeholder="Ej. completar una salida de 100 km con buenas sensaciones" /></label>
      <div className="profile-pair">
        <label>Zona horaria<input name="timezone" defaultValue={profile.timezone} required /></label>
        <label>Unidades<select name="unit_system" defaultValue={profile.unit_system}><option value="metric">Métricas</option><option value="imperial">Imperiales</option></select></label>
      </div>
      <div className="profile-pair">
        <label>FTP en watts <span>opcional</span><input name="ftp_watts" type="number" min="1" max="3000" defaultValue={profile.ftp_watts ?? ""} /></label>
        <label>FC máxima <span>opcional</span><input name="max_heart_rate_bpm" type="number" min="30" max="260" defaultValue={profile.max_heart_rate_bpm ?? ""} /></label>
      </div>
      <p className="profile-help">Déjalos vacíos si no los conoces. La aplicación no los estimará.</p>
      <fieldset className="sensor-fieldset"><legend>Sensores disponibles</legend><div>{sensors.map(([value, label]) => <label key={value}><input type="checkbox" name="sensors" value={value} defaultChecked={profile.sensors.includes(value)} /><span>{label}</span></label>)}</div></fieldset>
    </section>

    <section className="profile-card profile-week">
      <div className="profile-section-heading"><h2>Semana disponible</h2><p>Minutos y disciplinas posibles por día.</p></div>
      <div className="week-strip">
        {weekdays.map((day, weekday) => {
          const entry = availability.get(weekday);
          return <fieldset className="week-day" key={day}>
            <legend>{day}</legend>
            <label><span>Minutos</span><input name={`day_${weekday}_minutes`} type="number" min="0" max="1440" defaultValue={entry?.available_minutes ?? 0} /></label>
            <div className="day-sports">{sports.map((sport) => <label key={sport.value}><input name={`day_${weekday}_sports`} type="checkbox" value={sport.value} defaultChecked={entry?.preferred_sports.includes(sport.value)} /><span>{sport.label}</span></label>)}</div>
          </fieldset>;
        })}
      </div>
    </section>

    <section className="profile-card profile-zones">
      <div className="profile-section-heading"><div><h2>Zonas declaradas</h2><p>Añade únicamente rangos que ya utilizas.</p></div><button type="button" className="quiet-button" onClick={() => setZones((current) => [...current, { ...emptyZone }])}>Añadir zona</button></div>
      {zones.length === 0 ? <p className="profile-empty">No hay zonas configuradas. Puedes continuar sin ellas.</p> : <div className="zone-list">{zones.map((zone, index) => <div className="zone-row" key={index}>
        <label>Disciplina<select name="zone_sport" value={zone.sport} onChange={(event) => updateZone(index, { sport: event.target.value as ProfileSport })}>{sports.map((sport) => <option value={sport.value} key={sport.value}>{sport.label}</option>)}</select></label>
        <label>Métrica<select name="zone_metric" value={zone.metric} onChange={(event) => updateZone(index, { metric: event.target.value as TrainingZone["metric"] })}>{metrics.map((metric) => <option value={metric.value} key={metric.value}>{metric.label}</option>)}</select></label>
        <label>Nombre<input name="zone_name" value={zone.name} maxLength={40} required onChange={(event) => updateZone(index, { name: event.target.value })} /></label>
        <label>Mínimo<input name="zone_minimum" type="number" min="0" step="any" value={zone.minimum} required onChange={(event) => updateZone(index, { minimum: Number(event.target.value) })} /></label>
        <label>Máximo<input name="zone_maximum" type="number" min="0" step="any" value={zone.maximum} required onChange={(event) => updateZone(index, { maximum: Number(event.target.value) })} /></label>
        <label>Vigente desde<input name="zone_effective_from" type="date" value={zone.effective_from ?? ""} onChange={(event) => updateZone(index, { effective_from: event.target.value || null })} /></label>
        <button type="button" className="remove-zone" aria-label={`Eliminar zona ${zone.name || index + 1}`} onClick={() => setZones((current) => current.filter((_, zoneIndex) => zoneIndex !== index))}>Eliminar</button>
      </div>)}</div>}
    </section>
    <div className="profile-save"><p>Se guarda localmente. Garmin no recibe estos cambios.</p><button type="submit">Guardar perfil</button></div>
  </form>;
}
