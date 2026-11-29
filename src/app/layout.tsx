import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { Suspense } from "react";
import "./globals.css";
import { Nav } from "@/components/nav";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Sports Intelligence",
  description: "Quantitative sports research: calibrated forecasts, backtests and virtual simulations.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} antialiased`}>
      <body className="min-h-screen">
        <div className="flex min-h-screen flex-col md:flex-row">
          <Suspense fallback={<aside className="md:w-56" />}>
            <Nav />
          </Suspense>
          <main className="min-w-0 flex-1 px-4 py-5 md:px-8">{children}</main>
        </div>
      </body>
    </html>
  );
}
