import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "IndoDoc-Guard — UU PDP Document Extraction & HITL Review",
  description:
    "Indonesian back-office document extraction with local RapidOCR, Presidio PII redaction, deterministic PPN/NIK validation, and Human-in-the-Loop review.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="id">
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased">
        {children}
      </body>
    </html>
  );
}
