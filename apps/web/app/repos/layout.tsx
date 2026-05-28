import { AppShell } from "@/components/layout/AppShell";

export default function ReposLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return <AppShell>{children}</AppShell>;
}
