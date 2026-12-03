import Link from "next/link";
import { apiFetch, type AthleteProfile, type AthleteProfileResponse } from "../api";
import { ProfileForm } from "./profile-form";

export const dynamic = "force-dynamic";

const emptyProfile: AthleteProfile = { display_name: null, timezone: "America/Bogota", unit_system: "metric", goal: null, ftp_watts: null, max_heart_rate_bpm: null, sensors: [], zones: [], availability: [] };

export default async function ProfilePage({ searchParams }: { searchParams: Promise<{ saved?: string; error?: string }> }) {
  const params = await searchParams;
  let result: AthleteProfileResponse | null = null;
  try { result = await apiFetch<AthleteProfileResponse>("/api/profile"); } catch { /* explicit state below */ }
  return <main className="shell profile-shell" id="main-content">
    <header className="topbar"><Link className="brand-name" href="/">Garmin Coach</Link><nav className="topbar-nav" aria-label="Navegación principal"><Link href="/plan">Plan</Link><Link href="/workouts">Workouts</Link><span className="topbar-tag">Perfil y disponibilidad</span></nav></header>
    <Link className="back-link" href="/">← Volver al historial</Link>
    <section className="profile-heading"><p className="section-kicker">Fase 3 · planificación local</p><h1>Define el terreno antes del plan.</h1><p>Tu disponibilidad y tus zonas ponen límites claros. Los datos que falten permanecerán vacíos.</p></section>
    {params.saved ? <p className="notice" role="status">Perfil guardado. Ya está disponible para construir el calendario.</p> : null}
    {params.error ? <p className="notice error" role="alert">No se pudo guardar el perfil. Revisa los rangos, los días y la zona horaria.</p> : null}
    {!result ? <div className="empty-state"><h2>La API no responde</h2><p>Inicia el servidor de Python y vuelve a cargar. No se ha perdido ningún perfil guardado.</p></div> : <ProfileForm profile={result.profile ?? emptyProfile} />}
    <footer>Perfil local · fuente declarada por el usuario</footer>
  </main>;
}
