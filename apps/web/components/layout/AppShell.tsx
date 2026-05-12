import { ReactNode } from "react";
import { SidebarNav } from "./SidebarNav";
import { PanelLeftClose } from "lucide-react";

type Props = {
  children: ReactNode;
};

export function AppShell({ children }: Props) {
  return (
    <div className="flex min-h-screen bg-background text-foreground selection:bg-accent/50 overflow-x-hidden">
      {/* LEFT SIDEBAR (fixed width 220px) */}
      <aside className="fixed left-0 top-0 z-40 hidden h-screen w-[220px] border-r border-border bg-card lg:block">
        <div className="flex h-full flex-col p-4">
          <SidebarNav />
        </div>
      </aside>

      {/* Main Container */}
      <div className="flex flex-1 flex-col lg:pl-[220px]">
        {/* 3-Column Body: Center + Right */}
        <div className="flex flex-1 overflow-hidden">
          {/* CENTER: Main Content */}
          <main className="flex-1 overflow-y-auto p-6 min-w-0">
            <div className="mx-auto max-w-[1200px] space-y-6">
              {children}
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
