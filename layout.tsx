import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Schemes QA",
  description: "Voice agent for scheme eligibility & info — LiveKit + Bedrock + Sarvam STT/TTS",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

