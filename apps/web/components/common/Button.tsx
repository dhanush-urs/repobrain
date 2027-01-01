import * as React from "react";
import { cn } from "@/lib/utils";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "outline" | "ghost" | "danger" | "indigo";
  size?: "xs" | "sm" | "md" | "lg" | "icon";
  isLoading?: boolean;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      className,
      variant = "primary",
      size = "md",
      isLoading,
      children,
      disabled,
      ...props
    },
    ref
  ) => {
    const variants = {
      primary: "bg-[#EDEDED] text-[#0B0B0C] hover:opacity-90 font-medium",
      secondary:
        "bg-white/[0.03] text-[#EDEDED] border border-[#1C1C1F] hover:bg-white/[0.06] font-medium",
      outline:
        "bg-transparent border border-[#1C1C1F] hover:bg-white/[0.03] text-[#A1A1AA] hover:text-[#EDEDED] font-medium",
      ghost:
        "bg-transparent hover:bg-white/[0.03] text-[#A1A1AA] hover:text-[#EDEDED] font-medium",
      danger:
        "bg-critical/10 text-critical border border-critical/20 hover:bg-critical/20 font-medium",
      indigo:
        "bg-info/10 text-info border border-info/20 hover:bg-info/20 font-medium",
    };

    const sizes = {
      xs: "h-7 px-2 text-[12px] rounded-[4px]",
      sm: "h-8 px-3 text-[12px] rounded-[4px] gap-1.5",
      md: "h-8 px-3 text-[13px] rounded-[4px] gap-1.5",
      lg: "h-10 px-6 text-[14px] rounded-[4px] gap-2",
      icon: "h-7 w-7 flex items-center justify-center rounded-[4px]",
    };

    return (
      <button
        ref={ref}
        disabled={isLoading || disabled}
        className={cn(
          "inline-flex items-center justify-center transition-minimal focus:outline-none focus:ring-1 focus:ring-border/40 disabled:opacity-50 disabled:pointer-events-none whitespace-nowrap interactive-click",
          variants[variant],
          sizes[size],
          className
        )}
        {...props}
      >
        {isLoading ? (
          <svg className="mr-2 h-4 w-4 animate-spin" viewBox="0 0 24 24">
            <circle
              className="opacity-25"
              cx="12"
              cy="12"
              r="10"
              stroke="currentColor"
              strokeWidth="4"
              fill="none"
            />
            <path
              className="opacity-75"
              fill="currentColor"
              d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
            />
          </svg>
        ) : null}
        {children}
      </button>
    );
  }
);

Button.displayName = "Button";
