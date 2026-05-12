import { ReactNode } from "react";
import { cn } from "@/lib/utils";

type Props = {
  children: ReactNode;
  className?: string;
  interactive?: boolean;
};

export function Card({ children, className, interactive }: Props) {
  return (
    <div
      className={cn(
        "surface-flat p-4 rounded-[4px] space-y-3 transition-minimal",
        interactive && "interactive-hover cursor-pointer",
        className
      )}
    >
      {children}
    </div>
  );
}
