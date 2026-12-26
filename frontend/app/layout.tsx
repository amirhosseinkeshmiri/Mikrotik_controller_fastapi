import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AuthGate } from "@/components/auth-gate";
import { RouterConnection } from "@/components/router-connection";

import "@fontsource-variable/vazirmatn";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "MikroTik HotSpot Manager",
    template: "%s | MikroTik HotSpot Manager",
  },
  description: "Administration interface for a MikroTik HotSpot",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang={process.env.NEXT_PUBLIC_DESKTOP === "1" ? "fa" : "en"} dir={process.env.NEXT_PUBLIC_DESKTOP === "1" ? "rtl" : "ltr"}>
      <body>{process.env.NEXT_PUBLIC_DESKTOP === "1"
        ? <RouterConnection>{children}</RouterConnection>
        : <AuthGate>{children}</AuthGate>}</body>
    </html>
  );
}
