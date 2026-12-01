import "@fontsource-variable/manrope";
import "@fontsource/ibm-plex-mono/400.css";
import "./styles.css";
import type { Metadata } from "next";
import { ServiceWorker } from "./service-worker";

export const metadata: Metadata = {
  title: "Garmin Coach",
  description: "Tu historial deportivo, organizado para decidir qué entrenar.",
  manifest: "/manifest.webmanifest",
  appleWebApp: { capable: true, title: "Garmin Coach" },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="es">
      <body>
        <ServiceWorker />
        {children}
      </body>
    </html>
  );
}
