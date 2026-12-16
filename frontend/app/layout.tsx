import type { Metadata } from "next";
import { Inter } from "next/font/google";
import { AgentStatusProvider } from "@/components/shell/agent-status-provider";
import { AppShell } from "@/components/shell/app-shell";
import { ConnectionProvider } from "@/components/connections/connection-provider";
import { ToastProvider } from "@/components/shell/toast";
import { WorkspaceProvider } from "@/components/workspace/workspace-provider";
import "./globals.css";

const inter = Inter({ subsets: ["latin", "latin-ext"], variable: "--font-inter" });

export const metadata: Metadata = { title: "SQL Analyst" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={inter.variable}>
      <body>
        <AgentStatusProvider>
          <ConnectionProvider>
            <ToastProvider><WorkspaceProvider><AppShell>{children}</AppShell></WorkspaceProvider></ToastProvider>
          </ConnectionProvider>
        </AgentStatusProvider>
      </body>
    </html>
  );
}
