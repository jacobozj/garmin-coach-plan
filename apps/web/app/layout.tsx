import "@fontsource-variable/manrope";
import "@fontsource/ibm-plex-mono/400.css";
import "./styles.css";
import "./reports.css";
import type { Metadata, Viewport } from "next";
import { ServiceWorker } from "./service-worker";

export const metadata: Metadata = {
  title: "Garmin Coach",
  description: "Tu historial deportivo, organizado para decidir qué entrenar.",
  manifest: "/manifest.webmanifest",
  appleWebApp: { capable: true, title: "Garmin Coach" },
  icons: { apple: "/icon-192.png" },
};

export const viewport: Viewport = { themeColor: "#183747" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="es">
      <body>
        <ServiceWorker />
        <a className="skip-link" href="#main-content">Saltar al contenido</a>
        {children}
      </body>
    </html>
  );
}
