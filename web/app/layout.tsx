import "./globals.css";
import type { ReactNode } from "react";
import { APP_NAME } from "./brand";

export const metadata = { title: `${APP_NAME} – AI videos, on autopilot`, description: "Turn your channel's data into ready-to-post videos." };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <div className="aurora" aria-hidden="true" />
        <div className="grain" aria-hidden="true" />
        <main>{children}<footer className="trust"><a href="/privacy">Privacy</a> · <a href="/terms">Terms</a></footer></main>
      </body>
    </html>
  );
}
